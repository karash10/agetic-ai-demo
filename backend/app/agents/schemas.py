"""Structured-output schemas + normalisers shared by the rule-based and LLM extractors.
Validators are deliberately forgiving (LLMs write 'High', 'yes', null lists...) so one sloppy field
does not throw away an otherwise good record."""
import re
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

RiskTier = Literal["low", "medium", "high", "unknown"]
Oversight = Literal["none", "partial", "full", "unknown"]


def norm_risk(v: Any) -> str:
    s = str(v or "").strip().lower()
    if any(k in s for k in ("high", "critical", "tier 1", "tier1", "severe", "unacceptable")):
        return "high"
    if any(k in s for k in ("medium", "moderate", "tier 2", "tier2", "limited")):
        return "medium"
    if any(k in s for k in ("low", "minimal", "tier 3", "tier3")):
        return "low"
    return "unknown"


def norm_oversight(v: Any) -> str:
    s = str(v or "").strip().lower()
    if not s or s == "unknown":
        return "unknown"
    if s in ("none", "no", "nil", "n/a", "na", "not required") or s.startswith("no "):
        return "none"
    if any(k in s for k in ("full", "approval", "approve", "human-in-the-loop", "hitl", "all decisions")) or s in ("yes", "y"):
        return "full"
    if any(k in s for k in ("partial", "sampl", "review", "post", "spot", "periodic", "monitor")):
        return "partial"
    return "unknown"


def norm_bool(v: Any) -> bool | None:
    if isinstance(v, bool):
        return v
    s = str(v or "").strip().lower()
    if s in ("yes", "y", "true", "1"):
        return True
    if s in ("no", "n", "false", "0"):
        return False
    return None


def key_of(name: str) -> str:
    """Stable matching key across sources: 'Credit Scoring Engine' == 'credit-scoring engine'."""
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


class Evidence(BaseModel):
    ref: str = ""                 # segment ref: 'p2', 'AI Register!R3', 'section 3. Requirements'
    quote: str = ""               # verbatim text supporting the claim
    verified: bool = False        # set by us: did the quote really appear in the (redacted) source?


class AISystemRecord(BaseModel):
    name: str = Field(min_length=1)
    owner: str | None = None
    purpose: str | None = None
    risk_tier: RiskTier = "unknown"
    data_used: list[str] = []
    customer_facing: bool | None = None
    human_oversight: Oversight = "unknown"
    vendor: str | None = None
    extras: dict[str, str] = {}
    confidence: float = 0.5
    evidence: Evidence | None = None
    method: Literal["rule", "llm"] = "llm"
    flags: list[str] = []

    @field_validator("name", mode="before")
    @classmethod
    def _name(cls, v):
        return str(v).strip() if v is not None else v

    @field_validator("owner", "purpose", "vendor", mode="before")
    @classmethod
    def _blank_to_none(cls, v):
        s = str(v).strip() if v is not None else ""
        return None if s.lower() in ("", "null", "none", "n/a", "unknown", "not stated") else s

    @field_validator("risk_tier", mode="before")
    @classmethod
    def _risk(cls, v):
        return norm_risk(v)

    @field_validator("human_oversight", mode="before")
    @classmethod
    def _oversight(cls, v):
        return norm_oversight(v)

    @field_validator("customer_facing", mode="before")
    @classmethod
    def _cf(cls, v):
        return norm_bool(v)

    @field_validator("data_used", mode="before")
    @classmethod
    def _data(cls, v):
        if v is None:
            return []
        if isinstance(v, str):
            return [p.strip() for p in re.split(r"[,;/|]", v) if p.strip()]
        return [str(x).strip() for x in v if str(x).strip()]

    @field_validator("extras", mode="before")
    @classmethod
    def _extras(cls, v):
        return {str(k): str(x) for k, x in v.items()} if isinstance(v, dict) else {}

    @field_validator("confidence", mode="before")
    @classmethod
    def _conf(cls, v):
        try:
            return max(0.0, min(1.0, float(v)))
        except (TypeError, ValueError):
            return 0.5

    @field_validator("evidence", mode="before")
    @classmethod
    def _ev(cls, v):
        return v if isinstance(v, dict) else None

    @property
    def key(self) -> str:
        return key_of(self.name)


REQ_TYPES = ("owner", "human_oversight", "human_escalation", "inventory", "risk_assessment",
             "data_protection", "other")
REQ_APPLIES = ("all", "high", "medium", "low", "customer_facing")


class PolicyRequirement(BaseModel):
    id: str = ""
    text: str = Field(min_length=3)
    applies_to: str = "all"
    type: str = "other"
    confidence: float = 0.5
    evidence: Evidence | None = None

    @field_validator("type", mode="before")
    @classmethod
    def _type(cls, v):
        s = str(v or "").strip().lower().replace(" ", "_")
        return s if s in REQ_TYPES else "other"

    @field_validator("applies_to", mode="before")
    @classmethod
    def _applies(cls, v):
        s = str(v or "").strip().lower().replace("-", "_").replace(" ", "_")
        return s if s in REQ_APPLIES else "all"

    @field_validator("confidence", mode="before")
    @classmethod
    def _conf(cls, v):
        try:
            return max(0.0, min(1.0, float(v)))
        except (TypeError, ValueError):
            return 0.5

    @field_validator("evidence", mode="before")
    @classmethod
    def _ev(cls, v):
        return v if isinstance(v, dict) else None
