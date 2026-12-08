"""Custom OTel metrics (exported to Prometheus via the collector). Safe no-ops if OTel is not initialised."""
from opentelemetry import metrics

_m = metrics.get_meter("truvan")

llm_requests = _m.create_counter("llm_requests_total", description="LLM calls by model and outcome")
llm_latency = _m.create_histogram("llm_latency_seconds", unit="s", description="LLM call latency")
llm_tokens = _m.create_counter("llm_tokens_total", description="LLM tokens by direction")
json_repairs = _m.create_counter("json_repair_retries_total", description="Invalid-JSON repair prompts")
doc_parse_failures = _m.create_counter("doc_parse_failures_total", description="Documents that failed to parse")
redactions = _m.create_counter("redactions_total", description="Values redacted at source, by kind")
docs_processed = _m.create_counter("documents_processed_total", description="Documents by final status")
