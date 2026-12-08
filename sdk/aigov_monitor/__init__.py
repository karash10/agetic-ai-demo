"""aigov_monitor: three calls to put a client's AI app under AI Governance's watch.

    import aigov_monitor as tm
    tm.instrument(service="support-bot", otlp_endpoint="http://localhost:4318")   # optional: ship spans over OTLP
    tm.configure(base_url="http://localhost:8000", api_key="agk_...", system="Support Bot", owner="CX team")

    @tm.monitor_llm(model="gpt-4o-mini", vendor="OpenAI")
    def answer(prompt): ...

    tm.report_system()        # registers the system (and its usage so far) in the AI Governance inventory

Prompts/completions are NOT recorded unless capture_content=True, and are redacted at source when they are.
"""
import functools
import time
from dataclasses import dataclass, field

import httpx
from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SpanProcessor

from .redact import redact

__all__ = ["instrument", "configure", "monitor_llm", "report_system", "redact", "stats"]


@dataclass
class _State:
    base_url: str = "http://localhost:8000"
    api_key: str = ""
    system: str = "Unnamed AI system"
    owner: str | None = None
    purpose: str | None = None
    vendor: str | None = None
    environment: str | None = None
    customer_facing: bool | None = None
    models: set = field(default_factory=set)
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    errors: int = 0
    capture_content: bool = False


_S = _State()
_tracer = trace.get_tracer("aigov.monitor")


def stats() -> dict:
    return dict(calls=_S.calls, input_tokens=_S.input_tokens, output_tokens=_S.output_tokens, errors=_S.errors)


def instrument(service: str = "client-ai-app", otlp_endpoint: str | None = None,
               processor: SpanProcessor | None = None) -> TracerProvider:
    """Install a tracer provider. With otlp_endpoint, spans go to the client's own collector or AI Governance's."""
    provider = TracerProvider(resource=Resource.create({"service.name": service}))
    if otlp_endpoint:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=otlp_endpoint.rstrip("/") + "/v1/traces")))
    if processor:
        provider.add_span_processor(processor)
    trace.set_tracer_provider(provider)
    global _tracer
    _tracer = provider.get_tracer("aigov.monitor")
    return provider


def configure(**kw) -> None:
    for k, v in kw.items():
        if not hasattr(_S, k):
            raise TypeError(f"unknown option {k!r}")
        setattr(_S, k, v)


def _tokens(result) -> tuple[int, int]:
    """Understands OpenAI-style (.usage.prompt_tokens) and Anthropic-style (.usage.input_tokens) responses."""
    u = getattr(result, "usage", None) or (result.get("usage") if isinstance(result, dict) else None)
    if not u:
        return 0, 0
    g = (lambda k: u.get(k)) if isinstance(u, dict) else (lambda k: getattr(u, k, None))
    return int(g("prompt_tokens") or g("input_tokens") or 0), int(g("completion_tokens") or g("output_tokens") or 0)


def monitor_llm(model: str | None = None, vendor: str | None = None, name: str | None = None):
    """Decorator for any function that calls an LLM. Emits an OTel GenAI span; never raises because of monitoring."""
    def deco(fn):
        @functools.wraps(fn)
        def wrapper(*a, **kw):
            t0 = time.time()
            with _tracer.start_as_current_span(name or f"llm.{fn.__name__}") as span:
                span.set_attribute("gen_ai.request.model", model or "unknown")
                span.set_attribute("gen_ai.system", vendor or _S.vendor or "unknown")
                span.set_attribute("aigov.system", _S.system)
                if _S.capture_content and a:
                    span.set_attribute("gen_ai.prompt", redact(str(a[0]))[:2000])
                _S.calls += 1
                if model:
                    _S.models.add(model)
                try:
                    result = fn(*a, **kw)
                except Exception as e:
                    _S.errors += 1
                    span.record_exception(e)
                    span.set_status(trace.Status(trace.StatusCode.ERROR))
                    raise
                finally:
                    span.set_attribute("aigov.latency_s", round(time.time() - t0, 3))
                i, o = _tokens(result)
                _S.input_tokens += i
                _S.output_tokens += o
                span.set_attribute("gen_ai.usage.input_tokens", i)
                span.set_attribute("gen_ai.usage.output_tokens", o)
                if _S.capture_content:
                    span.set_attribute("gen_ai.completion", redact(str(result))[:2000])
                return result
        return wrapper
    return deco


def build_payload() -> dict:
    return {"name": _S.system, "owner": _S.owner, "purpose": _S.purpose, "vendor": _S.vendor,
            "models": sorted(_S.models), "environment": _S.environment, "customer_facing": _S.customer_facing,
            "usage": stats()}


def report_system(client: httpx.Client | None = None) -> dict:
    """POST this system and its usage to AI Governance's /ingest/systems. Safe to call repeatedly (versioned server-side)."""
    if not _S.api_key:
        raise RuntimeError("call configure(api_key=...) first")
    c = client or httpx.Client(timeout=10)
    r = c.post(f"{_S.base_url.rstrip('/')}/ingest/systems", json=build_payload(), headers={"X-Api-Key": _S.api_key})
    r.raise_for_status()
    return r.json()
