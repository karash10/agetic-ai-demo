"""Langfuse (LLM observability) + LangSmith (agent run trees). Each switches on only if its keys are set.

Privacy rule (same as the JD's 'redaction at source'): prompts/completions/inputs are MASKED in both
tools unless TRACE_CONTENT=true. What always flows: names, timings, token counts, model, tenant/document ids."""
import os

from app.config import settings

_HIDDEN = "[hidden: TRACE_CONTENT=false]"
_CONTENT_KEYS = {"content", "text", "body", "prompt", "messages", "input", "output", "quote", "arguments"}
_status = {"langfuse": False, "langsmith": False}
_done = False


def _mask(data=None, **_):
    """Langfuse mask hook: strip prompt/completion text from every observation, keep structure."""
    if settings.trace_content:
        return data
    if isinstance(data, dict):
        return {k: (_HIDDEN if k in _CONTENT_KEYS else _mask(v)) for k, v in data.items()}
    if isinstance(data, (list, tuple)):
        if data and all(isinstance(x, dict) and "role" in x for x in data):   # chat message list
            return _HIDDEN
        return [_mask(x) for x in data]
    if isinstance(data, str) and len(data) > 120:
        return _HIDDEN
    return data


def init_llm_observability() -> dict:
    global _done
    if _done:
        return _status
    _done = True
    if settings.langfuse_public_key and settings.langfuse_secret_key:
        os.environ.setdefault("LANGFUSE_PUBLIC_KEY", settings.langfuse_public_key)
        os.environ.setdefault("LANGFUSE_SECRET_KEY", settings.langfuse_secret_key)
        os.environ.setdefault("LANGFUSE_HOST", settings.langfuse_host)
        from langfuse import Langfuse
        Langfuse(public_key=settings.langfuse_public_key, secret_key=settings.langfuse_secret_key,
                 host=settings.langfuse_host, mask=_mask)          # registers the singleton get_client() returns
        _status["langfuse"] = True
    if settings.langsmith_api_key:
        os.environ.setdefault("LANGSMITH_API_KEY", settings.langsmith_api_key)
        os.environ.setdefault("LANGSMITH_PROJECT", settings.langsmith_project)
        os.environ.setdefault("LANGSMITH_TRACING", "true")
        hide = "false" if settings.trace_content else "true"
        for k in ("LANGSMITH_HIDE_INPUTS", "LANGSMITH_HIDE_OUTPUTS", "LANGCHAIN_HIDE_INPUTS", "LANGCHAIN_HIDE_OUTPUTS"):
            os.environ.setdefault(k, hide)
        _status["langsmith"] = True
    return _status


def flush() -> None:
    """Short-lived processes (CLI, tests, evals) must flush before exit or the last spans are lost."""
    if _status["langfuse"]:
        from langfuse import get_client
        get_client().flush()
    if _status["langsmith"]:
        try:
            from langsmith import Client
            Client().flush()
        except Exception:  # noqa: BLE001
            pass


def openai_client_class():
    """Return the Langfuse-wrapped OpenAI client when enabled, else the plain one."""
    init_llm_observability()
    if _status["langfuse"]:
        from langfuse.openai import OpenAI  # drop-in wrapper: records generations, tokens, cost
        return OpenAI
    from openai import OpenAI
    return OpenAI
