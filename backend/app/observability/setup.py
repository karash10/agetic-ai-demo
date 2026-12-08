"""Single entry point: every process (API, CLI, tests, evals) calls init_observability() first."""
from app.observability.llm_obs import flush as _flush_llm
from app.observability.llm_obs import init_llm_observability
from app.observability.logging import init_logging
from app.observability.otel import init_otel

_status: dict | None = None


def init_observability() -> dict:
    global _status
    if _status is None:
        init_logging()
        init_otel()
        _status = init_llm_observability()
    return _status


def flush_observability() -> None:
    """Call at the end of short-lived processes so buffered spans/logs/metrics are not lost."""
    from opentelemetry import metrics, trace
    _flush_llm()
    for provider in (trace.get_tracer_provider(), metrics.get_meter_provider()):
        if hasattr(provider, "force_flush"):
            provider.force_flush()
