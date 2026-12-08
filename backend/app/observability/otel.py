"""OpenTelemetry setup: traces, metrics, logs. No-op when no endpoint is configured."""
import logging

from app.config import settings

_initialised = False


def init_otel() -> None:
    global _initialised
    if _initialised or not settings.otel_exporter_otlp_endpoint:
        return
    from opentelemetry import metrics, trace
    try:  # OTel >= 1.46 moved the logs modules out of the private namespace
        from opentelemetry.exporter.otlp.proto.http.log_exporter import OTLPLogExporter
        from opentelemetry.sdk.logs import LoggerProvider
        from opentelemetry.sdk.logs.export import BatchLogRecordProcessor
    except ImportError:
        from opentelemetry.exporter.otlp.proto.http._log_exporter import OTLPLogExporter
        from opentelemetry.sdk._logs import LoggerProvider
        from opentelemetry.sdk._logs.export import BatchLogRecordProcessor
    from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.metrics import MeterProvider
    from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    base = settings.otel_exporter_otlp_endpoint.rstrip("/")
    resource = Resource.create({"service.name": settings.otel_service_name})

    tp = TracerProvider(resource=resource)
    tp.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=f"{base}/v1/traces")))
    trace.set_tracer_provider(tp)

    reader = PeriodicExportingMetricReader(OTLPMetricExporter(endpoint=f"{base}/v1/metrics"))
    metrics.set_meter_provider(MeterProvider(resource=resource, metric_readers=[reader]))

    lp = LoggerProvider(resource=resource)
    lp.add_log_record_processor(BatchLogRecordProcessor(OTLPLogExporter(endpoint=f"{base}/v1/logs")))
    logging.getLogger().addHandler(_OtelLogHandler(lp.get_logger("truvan")))
    _initialised = True


class _OtelLogHandler(logging.Handler):
    """Bridge Python logging -> OTel logs (the SDK no longer ships LoggingHandler). Trace/span ids are
    attached from the current context, so Grafana can jump from a log line to its trace."""

    _SEV = {logging.DEBUG: 5, logging.INFO: 9, logging.WARNING: 13, logging.ERROR: 17, logging.CRITICAL: 21}

    def __init__(self, otel_logger):
        super().__init__()
        self._logger = otel_logger

    def emit(self, record: logging.LogRecord) -> None:
        try:
            from opentelemetry._logs import LogRecord, SeverityNumber
            sev = max((v for k, v in self._SEV.items() if k <= record.levelno), default=9)
            self._logger.emit(LogRecord(
                timestamp=int(record.created * 1e9), severity_text=record.levelname,
                severity_number=SeverityNumber(sev), body=self.format(record),
                attributes={"logger": record.name}))
        except Exception:  # never let telemetry break the app
            pass


def instrument_app(app) -> None:
    if not _initialised:
        return
    from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
    from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor

    FastAPIInstrumentor.instrument_app(app)
    HTTPXClientInstrumentor().instrument()
