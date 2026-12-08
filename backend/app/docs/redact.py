"""Redaction at source. Runs BEFORE any text reaches an LLM or a telemetry backend.
Same value -> same placeholder within a document ([EMAIL_1]), so structure survives but identity doesn't.
The placeholder->original map stays local (never stored with the extraction, never sent out).

Known limit (deliberate for the MVP): person names are not redacted; owners must stay legible for
governance checks. Presidio-based NER is the planned upgrade."""
import re
from collections import Counter
from dataclasses import dataclass, field

from app.docs.parse import ParsedDoc, Segment, Table
from app.observability import metrics
from app.observability.trace import span_here, traced


def _luhn(digits: str) -> bool:
    s, alt = 0, False
    for ch in reversed(digits):
        d = int(ch)
        if alt:
            d = d * 2 - 9 if d * 2 > 9 else d * 2
        s += d
        alt = not alt
    return s % 10 == 0


# Order matters: most specific first, so a card number is not eaten as a phone number.
PATTERNS: list[tuple[str, re.Pattern, callable]] = [
    ("SECRET", re.compile(r"\b(?:sk-[A-Za-z0-9_\-]{16,}|AKIA[0-9A-Z]{16}|ghp_[A-Za-z0-9]{30,})\b"), lambda m: True),
    ("EMAIL", re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}"), lambda m: True),
    ("CARD", re.compile(r"\b(?:\d[ \-]?){13,16}\b"), lambda m: _luhn(re.sub(r"\D", "", m)) and 13 <= len(re.sub(r"\D", "", m)) <= 16),
    ("SSN", re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), lambda m: True),
    ("PHONE", re.compile(r"\+\d{1,3}(?:[\s\-]?\d){8,12}\b|\b[6-9]\d{9}\b|\(?\b\d{3}\)?[\s.\-]\d{3}[\s.\-]\d{4}\b"), lambda m: True),
    ("AADHAAR", re.compile(r"\b[2-9]\d{3}\s?\d{4}\s?\d{4}\b"), lambda m: True),
    ("PAN", re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b"), lambda m: True),
    ("IP", re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"), lambda m: all(int(p) <= 255 for p in m.split("."))),
]


@dataclass
class Redactor:
    counts: Counter = field(default_factory=Counter)
    mapping: dict[str, str] = field(default_factory=dict)      # placeholder -> original (local only)
    _ids: dict[tuple[str, str], str] = field(default_factory=dict)

    def _placeholder(self, kind: str, value: str) -> str:
        k = (kind, value)
        if k not in self._ids:
            n = sum(1 for kk in self._ids if kk[0] == kind) + 1
            ph = f"[{kind}_{n}]"
            self._ids[k] = ph
            self.mapping[ph] = value
            self.counts[kind] += 1          # DISTINCT values (the same value in a table and a segment counts once)
        return self._ids[k]

    def text(self, s: str) -> str:
        for kind, pat, ok in PATTERNS:
            s = pat.sub(lambda m, kind=kind, ok=ok: self._placeholder(kind, m.group(0)) if ok(m.group(0)) else m.group(0), s)
        return s


@traced("docs.redact", "tool", capture=False, otel=False)
def redact_document(doc: ParsedDoc) -> tuple[ParsedDoc, Redactor]:
    """Return a redacted copy of the document (segments and table cells) plus the redactor stats."""
    with span_here("docs.redact") as span:
        r = Redactor()
        out = ParsedDoc(
            doc.kind,
            [Segment(s.ref, r.text(s.text)) for s in doc.segments],
            [Table(t.sheet, [r.text(h) for h in t.header],
                   [(n, {r.text(k): r.text(v) for k, v in rec.items()}) for n, rec in t.rows]) for t in doc.tables],
        )
        total = sum(r.counts.values())
        span.set_attribute("redactions.total", total)       # counts only, never values
        for kind, n in r.counts.items():
            metrics.redactions.add(n, {"kind": kind})
        return out, r
