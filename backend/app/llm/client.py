"""Provider-agnostic LLM client (OpenAI-compatible; currently OpenRouter / Nemotron).
Adds: retry with backoff on 429/5xx, JSON-mode fallback, tolerant JSON extraction, OTel spans + metrics."""
import json
import re
import time

from openai import APIConnectionError, APIStatusError, APITimeoutError, BadRequestError, RateLimitError
from opentelemetry import trace

from app.config import settings
from app.observability import metrics
from app.observability.llm_obs import openai_client_class
from app.observability.logging import log

_tracer = trace.get_tracer("truvan.llm")
_client = None
USAGE = {"calls": 0, "input_tokens": 0, "output_tokens": 0}     # process-wide counters (evals report on these)


def get_client():
    global _client
    if _client is None:
        c = openai_client_class()(base_url=settings.llm_base_url, api_key=settings.llm_api_key)
        if settings.langsmith_api_key:
            from langsmith.wrappers import wrap_openai   # LLM call appears as an 'llm' run in LangSmith
            c = wrap_openai(c)
        _client = c
    return _client


# When Langfuse is on, its OpenAI wrapper already records the generation (tokens, cost, latency).
# Our OTel span then uses llm.* names so Langfuse does not ingest it as a second, duplicate generation.
_GENAI = not (settings.langfuse_public_key and settings.langfuse_secret_key)
_ATTR_MODEL = "gen_ai.request.model" if _GENAI else "llm.model"
_ATTR_IN = "gen_ai.usage.input_tokens" if _GENAI else "llm.input_tokens"
_ATTR_OUT = "gen_ai.usage.output_tokens" if _GENAI else "llm.output_tokens"


def _create(args: dict, attempts: int = 4):
    delay, last = 2.0, None
    for i in range(attempts):
        try:
            return get_client().chat.completions.create(**args)
        except (RateLimitError, APIConnectionError, APITimeoutError) as e:
            last = e
        except BadRequestError:
            raise
        except APIStatusError as e:
            if e.status_code < 500:
                raise
            last = e
        if i < attempts - 1:
            time.sleep(delay)
            delay *= 2
    raise last


def chat(messages: list[dict], json_mode: bool = False, **kw) -> str:
    model = settings.llm_model
    with _tracer.start_as_current_span("llm.chat") as span:
        span.set_attribute(_ATTR_MODEL, model)
        args = dict(model=model, messages=messages, **kw)
        if json_mode:
            args["response_format"] = {"type": "json_object"}
        t0, outcome = time.time(), "ok"
        try:
            try:
                resp = _create(args)
            except BadRequestError:
                if not json_mode:
                    raise
                args.pop("response_format")            # provider rejected JSON mode: fall back to prompt-only
                span.set_attribute("llm.json_mode_fallback", True)
                resp = _create(args)
        except Exception as e:
            outcome = type(e).__name__
            raise
        finally:
            metrics.llm_requests.add(1, {"model": model, "outcome": outcome})
            metrics.llm_latency.record(time.time() - t0, {"model": model})
        log.info("llm_call", model=model, seconds=round(time.time() - t0, 2),
                 input_tokens=getattr(resp.usage, "prompt_tokens", None),
                 output_tokens=getattr(resp.usage, "completion_tokens", None))
        USAGE["calls"] += 1
        USAGE["input_tokens"] += getattr(resp.usage, "prompt_tokens", 0) or 0
        USAGE["output_tokens"] += getattr(resp.usage, "completion_tokens", 0) or 0
        if resp.usage:
            span.set_attribute(_ATTR_IN, resp.usage.prompt_tokens)
            span.set_attribute(_ATTR_OUT, resp.usage.completion_tokens)
            metrics.llm_tokens.add(resp.usage.prompt_tokens or 0, {"model": model, "direction": "input"})
            metrics.llm_tokens.add(resp.usage.completion_tokens or 0, {"model": model, "direction": "output"})
        return resp.choices[0].message.content or ""


def extract_json(text: str):
    """Pull a JSON value out of model output: strips <think> blocks and ``` fences, tolerates chatter."""
    t = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", t, flags=re.S)
    if fence:
        t = fence.group(1).strip()
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        pass
    start, end = t.find("{"), t.rfind("}")
    if start != -1 and end > start:
        try:
            return json.loads(t[start:end + 1])
        except json.JSONDecodeError as e:
            raise ValueError(f"invalid JSON: {e}") from e
    raise ValueError("no JSON object found in the reply")


def chat_json(messages: list[dict], **kw):
    return extract_json(chat(messages, json_mode=True, **kw))
