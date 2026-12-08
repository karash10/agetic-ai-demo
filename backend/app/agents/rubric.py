"""The governance rubric, kept as DATA so the founders own it and engineering just executes it.
Changing a threshold or keyword here changes behaviour without touching checker logic."""

HIGH_RISK_DEFINITION = (
    "A high-risk AI system is any system that makes or materially influences decisions about credit, fraud, "
    "or customer onboarding, or that processes sensitive personal data."
)

# Cheap first-pass signal. A hit does NOT create a finding by itself; it asks the LLM judge to decide.
HIGH_RISK_KEYWORDS = (
    "credit", "loan", "lending", "underwrit", "mortgage", "fraud", "onboarding", "kyc", "aml",
    "pre-approval", "pre approval", "scoring",
)
SENSITIVE_DATA_KEYWORDS = ("pan", "aadhaar", "ssn", "biometric", "health", "medical", "passport", "credit bureau")

# Routing thresholds (human-in-the-loop policy)
AUTO_ACCEPT_MIN_CONFIDENCE = 0.85     # at/above, with evidence and no conflict -> accepted without a human
ESCALATE_BELOW_CONFIDENCE = 0.5       # below -> senior (admin) review
ESCALATE_SEVERITIES = ("high",)       # high severity always gets senior sign-off

# Confidence the rules themselves carry (exact logic on structured fields vs. fuzzier comparisons)
RULE_BASE_CONFIDENCE = 0.97
CONFLICT_BASE_CONFIDENCE = 0.7
