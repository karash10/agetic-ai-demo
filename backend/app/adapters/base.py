"""Adapter contract. Every connector turns some external source into the SAME normalised record
(AISystemRecord), tagged with its source, so one inventory can be reconciled across register, documents,
code and runtime telemetry.

Least-privilege rule for all adapters: read-only access, and never store raw content: only redacted
facts and evidence references (file:line + the import statement), which is what the JD asks for."""
from typing import Protocol

from app.agents.schemas import AISystemRecord

# Source names used across the system (stored in ai_system_versions.source)
SOURCE_LABELS = {
    "register": "AI register",
    "document": "a policy document",
    "code": "a code scan",
    "sdk": "runtime telemetry",
}


class Adapter(Protocol):
    name: str
    source: str                                   # one of SOURCE_LABELS

    def scan(self) -> tuple[list[AISystemRecord], dict]:
        """Return (normalised records, scan stats). Must not raise on partial failure: report it in stats."""
