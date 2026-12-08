"""Step-1 smoke test: confirm the OpenCode key, base URL and model work (incl. JSON output).
Run from backend/:  python smoke_llm.py            -> lists models
                    python smoke_llm.py <model-id>  -> chat + JSON test
"""
import sys

from app.config import settings
from app.llm.client import get_client

if not settings.llm_api_key:
    sys.exit("LLM_API_KEY not set in backend/.env")

c = get_client()
if len(sys.argv) < 2 and not settings.llm_model:
    for m in c.models.list().data:
        print(m.id)
    sys.exit(0)

settings.llm_model = sys.argv[1] if len(sys.argv) > 1 else settings.llm_model
from app.llm.client import chat, chat_json  # noqa: E402

print("chat:", chat([{"role": "user", "content": "Reply with the single word: pong"}]))
print("json:", chat_json([{"role": "user", "content": 'Return JSON {"ok": true, "n": 3}'}]))
