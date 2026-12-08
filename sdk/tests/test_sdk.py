import types

import httpx
import pytest
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

import truvan_monitor as tm
from truvan_monitor import _S


@pytest.fixture()
def spans():
    exp = InMemorySpanExporter()
    tm.instrument(service="t", processor=SimpleSpanProcessor(exp))
    _S.calls = _S.input_tokens = _S.output_tokens = _S.errors = 0
    _S.models.clear()
    _S.capture_content = False
    return exp


def resp(i=10, o=5):
    return types.SimpleNamespace(usage=types.SimpleNamespace(prompt_tokens=i, completion_tokens=o))


def test_span_and_usage(spans):
    @tm.monitor_llm(model="m1", vendor="V")
    def f(p):
        return resp(10, 5)
    f("hi")
    s = spans.get_finished_spans()[0]
    assert s.attributes["gen_ai.request.model"] == "m1"
    assert s.attributes["gen_ai.usage.input_tokens"] == 10
    assert tm.stats()["output_tokens"] == 5
    assert "gen_ai.prompt" not in s.attributes          # content off by default


def test_content_is_redacted_at_source(spans):
    tm.configure(capture_content=True)

    @tm.monitor_llm(model="m1")
    def f(p):
        return resp()
    f("mail jo@example.com card 4111 1111 1111 1111 ssn 123-45-6789")
    prompt = spans.get_finished_spans()[0].attributes["gen_ai.prompt"]
    assert "jo@example.com" not in prompt and "4111" not in prompt and "123-45" not in prompt
    assert "[EMAIL]" in prompt and "[CARD]" in prompt and "[SSN]" in prompt


def test_errors_counted_and_reraised(spans):
    @tm.monitor_llm(model="m1")
    def f(p):
        raise ValueError("boom")
    with pytest.raises(ValueError):
        f("x")
    assert tm.stats()["errors"] == 1 and spans.get_finished_spans()[0].status.status_code.name == "ERROR"


def test_report_payload_and_header(spans):
    seen = {}

    def handler(req: httpx.Request):
        seen["key"], seen["body"] = req.headers["x-truvan-key"], req.content
        return httpx.Response(200, json={"ok": True})
    tm.configure(api_key="tvk_x", system="Bot", owner="Me")

    @tm.monitor_llm(model="m2")
    def f(p):
        return resp(3, 4)
    f("x")
    out = tm.report_system(httpx.Client(transport=httpx.MockTransport(handler)))
    assert out == {"ok": True} and seen["key"] == "tvk_x"
    assert b'"m2"' in seen["body"] and b'"input_tokens":3' in seen["body"].replace(b" ", b"")
