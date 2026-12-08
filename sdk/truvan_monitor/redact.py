"""Redaction at source: sensitive values never leave the client's process, not even in telemetry."""
import re

_PATTERNS = [
    ("EMAIL", re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")),
    ("SECRET", re.compile(r"\b(?:sk-[A-Za-z0-9_\-]{16,}|AKIA[0-9A-Z]{16}|ghp_[A-Za-z0-9]{30,})\b")),
    ("CARD", re.compile(r"\b(?:\d[ -]?){13,19}\b")),
    ("SSN", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("PHONE", re.compile(r"(?<!\w)\+?\d[\d ()-]{8,}\d")),
]


def _luhn(digits: str) -> bool:
    s, alt = 0, False
    for ch in reversed(digits):
        d = int(ch)
        if alt:
            d = d * 2 - 9 if d * 2 > 9 else d * 2
        s, alt = s + d, not alt
    return s % 10 == 0


def redact(text: str) -> str:
    for kind, rx in _PATTERNS:
        def sub(m, kind=kind):
            if kind == "CARD":
                digits = re.sub(r"\D", "", m.group(0))
                return f"[{kind}]" if 13 <= len(digits) <= 19 and _luhn(digits) else m.group(0)
            return f"[{kind}]"
        text = rx.sub(sub, text)
    return text
