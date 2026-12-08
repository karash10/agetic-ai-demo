"""One decorator that makes a function show up everywhere:
   * OpenTelemetry span  -> Tempo / Grafana   (always)
   * Langfuse @observe   -> Langfuse trace tree (if keys set)
   * LangSmith @traceable -> LangSmith run tree (if key set)

    @traced("extract", kind="agent")                  # inputs/outputs captured only if TRACE_CONTENT=true
    @traced("parse", kind="tool", capture=False)      # NEVER captured (e.g. takes raw, unredacted bytes)
"""
import functools
from contextlib import contextmanager

from opentelemetry import trace as otel_trace

from app.config import settings

_tracer = otel_trace.get_tracer("truvan.app")
_LANGFUSE_ON = bool(settings.langfuse_public_key and settings.langfuse_secret_key)


@contextmanager
def span_here(name: str):
    """Yield a span to put attributes on. Langfuse's @observe already opened one (and it also flows to Tempo,
    since Langfuse shares the global OTel provider), so reuse it instead of emitting a duplicate."""
    if _LANGFUSE_ON:
        yield otel_trace.get_current_span()
    else:
        with _tracer.start_as_current_span(name) as s:
            yield s


def traced(name: str, kind: str = "span", capture: bool | None = None, otel: bool = True):
    """kind: span | agent | tool | chain | generation | evaluator (Langfuse observation types).
    otel=False when the function already opens its own OTel span (avoids duplicate spans in Tempo)."""
    capture_io = settings.trace_content if capture is None else (capture and settings.trace_content)

    def deco(fn):
        @functools.wraps(fn)
        def otel_wrapped(*a, **kw):
            with _tracer.start_as_current_span(name) as span:
                span.set_attribute("truvan.kind", kind)
                return fn(*a, **kw)

        f = otel_wrapped if (otel and not _LANGFUSE_ON) else fn
        if settings.langsmith_api_key:
            from langsmith import traceable
            extra = {} if capture_io else {"process_inputs": lambda _: {}, "process_outputs": lambda _: {}}
            f = traceable(name=name, run_type="llm" if kind == "generation" else "chain", **extra)(f)
        if settings.langfuse_public_key and settings.langfuse_secret_key:
            from langfuse import observe
            f = observe(name=name, as_type=kind, capture_input=capture_io, capture_output=capture_io)(f)
        return f

    return deco


@contextmanager
def trace_context(*, session_id: str | None = None, user_id: str | None = None, name: str | None = None,
                  tags: list[str] | None = None, metadata: dict | None = None):
    """Attach tenant/document/user to every Langfuse observation created inside the block."""
    if not (settings.langfuse_public_key and settings.langfuse_secret_key):
        yield
        return
    from langfuse import propagate_attributes
    md = {k: str(v)[:200] for k, v in (metadata or {}).items()}
    with propagate_attributes(session_id=session_id, user_id=user_id, trace_name=name, tags=tags, metadata=md):
        yield
