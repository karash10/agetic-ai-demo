"""A pretend client AI app, monitored by truvan_monitor.
    python examples/chatbot.py --key tvk_...        (create a key as admin: POST /ingest/keys, or the UI's Connectors page)
Uses a fake LLM so it runs offline; swap `fake_llm` for a real OpenAI/Anthropic call and nothing else changes."""
import argparse
import types

import truvan_monitor as tm

ap = argparse.ArgumentParser()
ap.add_argument("--key", required=True)
ap.add_argument("--api", default="http://localhost:8000")
ap.add_argument("--otlp", default="http://localhost:4318")
a = ap.parse_args()

tm.instrument(service="support-bot", otlp_endpoint=a.otlp)
tm.configure(base_url=a.api, api_key=a.key, system="Warehouse Support Bot", owner="Customer Experience",
             purpose="Answers customer questions about orders", vendor="OpenAI", environment="prod",
             customer_facing=True)


@tm.monitor_llm(model="gpt-4o-mini", vendor="OpenAI")
def fake_llm(prompt: str):
    return types.SimpleNamespace(text=f"echo: {prompt}", usage=types.SimpleNamespace(prompt_tokens=len(prompt) // 4 + 5, completion_tokens=12))


for q in ["Where is my order?", "Email me at jo@example.com about a refund", "Cancel order 4411"]:
    print(fake_llm(q).text)

print("reported:", tm.report_system())
tm.trace.get_tracer_provider().force_flush()
