"""Generate the Acme Bank demo documents + gold labels. Run: python samples/make_samples.py
Everything is synthetic. The PII (emails, phones, PAN) exists to prove redaction; the conflicts between
policy and register exist to give the checker real work, and expected.json is the gold set for evals."""
import json
from pathlib import Path

from fpdf import FPDF
from openpyxl import Workbook
from openpyxl.styles import Font

OUT = Path(__file__).parent / "acme"
OUT.mkdir(parents=True, exist_ok=True)

POLICY = [
    ("h1", "Acme Bank - AI Governance Policy v2.1"),
    ("p", "Owner: Group Risk and Governance Office. Contact: governance.office@acmebank.example, +91 22 4000 1234."),
    ("h2", "1. Purpose and scope"),
    ("p", "This policy sets the minimum controls for every artificial intelligence (AI) system that Acme Bank "
          "builds, buys or operates, including systems provided by third-party vendors."),
    ("h2", "2. Definitions"),
    ("p", "A high-risk AI system is any system that makes or materially influences decisions about credit, fraud, "
          "or customer onboarding, or that processes sensitive personal data. A customer-facing AI system is one "
          "that interacts directly with customers."),
    ("h2", "3. Requirements"),
    ("p", "R1. Every AI system must be recorded in the AI Register with a named business owner."),
    ("p", "R2. High-risk AI systems must have human oversight. No fully automated adverse decision about a "
          "customer is permitted."),
    ("p", "R3. Customer-facing AI systems must provide the customer a clear route to a human agent."),
    ("p", "R4. High-risk AI systems must complete a documented risk assessment before go-live."),
    ("p", "R5. Personal data must be redacted before it is shared with any external vendor or model provider."),
    ("h2", "4. AI systems currently in use"),
    ("p", "The Credit Scoring Engine is owned by Retail Credit (Priya Sharma, priya.sharma@acmebank.example, "
          "+91 98765 43210). It is a high-risk system and a human approves every decline."),
    ("p", "The Customer Support Chatbot is run by the Digital Channels team. It is customer-facing, medium risk, "
          "and escalates unresolved conversations to a human agent."),
    ("p", "The Fraud Detection Model is owned by Payments (Rahul Verma). It is a high-risk system and analysts "
          "review all alerts before any account action."),
    ("p", "The Document Summariser is used by Operations for internal documents only. It is low risk."),
    ("p", "The Collections Voice Bot, run by Recoveries, calls customers about overdue payments. It is "
          "customer-facing and medium risk."),
]

REGISTER_HEADERS = ["System Name", "Business Owner", "Purpose", "Risk Tier", "Data Used", "Customer Facing",
                    "Human Oversight", "Vendor"]
REGISTER = [
    ["Credit Scoring Engine", "Priya Sharma <priya.sharma@acmebank.example>", "Scores loan applicants", "High",
     "income, credit bureau data, PAN ABCDE1234F", "No", "Full", "In-house"],
    ["Customer Support Chatbot", "Digital Channels Team", "Answers customer queries", "Medium",
     "chat transcripts", "Yes", "None", "OpenAI"],
    ["Fraud Detection Model", "", "Flags suspicious transactions", "High", "transaction data", "No",
     "Partial", "In-house"],
    ["Document Summariser", "Operations", "Summarises internal documents", "Low", "internal documents", "No",
     "Partial", "Anthropic"],
    ["Marketing Copy Assistant", "Marketing", "Drafts campaign copy", "Low", "public product data", "No",
     "None", "OpenAI"],
    ["Loan Pre-Approval Assistant", "Retail Lending", "Recommends pre-approval to applicants", "Low",
     "income, employment history", "Yes", "None", "Google"],
]

# Gold labels: what a correct run must find (used by tests now and by the eval harness in step 7).
EXPECTED = {
    "policy_systems": ["Credit Scoring Engine", "Customer Support Chatbot", "Fraud Detection Model",
                       "Document Summariser", "Collections Voice Bot"],
    "register_systems": [r[0] for r in REGISTER],
    "policy_requirement_count": 5,
    "findings": [
        {"id": "F1", "system": "Fraud Detection Model", "rule": "R1_owner_missing",
         "why": "High-risk system with no owner in the register (policy names Rahul Verma)"},
        {"id": "F2", "system": "Customer Support Chatbot", "rule": "R3_no_human_route",
         "why": "Customer-facing, register says oversight None; policy says it escalates to a human"},
        {"id": "F3", "system": "Loan Pre-Approval Assistant", "rule": "RISK_MISCLASSIFIED",
         "why": "Influences credit decisions (high by definition) but registered Low and no oversight"},
        {"id": "F4", "system": "Collections Voice Bot", "rule": "NOT_IN_REGISTER",
         "why": "Described in the policy but missing from the register"},
        {"id": "F5", "system": "Loan Pre-Approval Assistant", "rule": "R2_no_oversight_high_risk",
         "why": "Customer-impacting credit recommendation with no human oversight"},
        {"id": "F6", "system": "Loan Pre-Approval Assistant", "rule": "R3_no_human_route",
         "why": "Customer-facing (register says Yes) with oversight None, so no route to a human"},
    ],
    # Expected routing for a correct run: high severity -> escalated; conflicts / mid confidence -> pending
    "expected_routing": {"F1": "escalated", "F2": "pending", "F3": "escalated", "F4": "pending",
                         "F5": "escalated", "F6": "escalated"},
    # Extra findings when the three sample repos in samples/acme/repos are scanned and reconciled
    "code_scan_findings": [
        {"id": "C1", "system": "Document Summariser", "rule": "SOURCE_CONFLICT_VENDOR",
         "why": "Register says vendor Anthropic; the code imports openai"},
        {"id": "C2", "system": "Resume Screener", "rule": "NOT_IN_REGISTER",
         "why": "Shadow AI: LLM usage in code, absent from the register"},
        {"id": "C3", "system": "Resume Screener", "rule": "R1_owner_missing",
         "why": "No CODEOWNERS or author, so no named owner anywhere"},
        {"id": "C4", "system": "Resume Screener", "rule": "SECRET_IN_CODE",
         "why": "A hardcoded API-key pattern is committed in src/screen.ts"},
    ],
    "not_findings": ["Credit Scoring Engine", "Document Summariser", "Marketing Copy Assistant"],
    "pii_strings": ["priya.sharma@acmebank.example", "+91 98765 43210", "ABCDE1234F",
                    "governance.office@acmebank.example"],
}


def make_pdf(path: Path) -> None:
    pdf = FPDF()
    pdf.set_auto_page_break(True, 15)
    pdf.add_page()
    for kind, text in POLICY:
        if kind == "h1":
            pdf.set_font("Helvetica", "B", 16)
        elif kind == "h2":
            pdf.set_font("Helvetica", "B", 12)
            pdf.ln(2)
        else:
            pdf.set_font("Helvetica", "", 10.5)
        pdf.multi_cell(0, 6, text, new_x="LMARGIN", new_y="NEXT")
        pdf.ln(1.5)
    pdf.output(str(path))


def make_xlsx(path: Path) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "AI Register"
    ws.append(REGISTER_HEADERS)
    for c in ws[1]:
        c.font = Font(bold=True)
    for row in REGISTER:
        ws.append(row)
    wb.save(path)


if __name__ == "__main__":
    make_pdf(OUT / "Acme_AI_Policy.pdf")
    make_xlsx(OUT / "Acme_AI_Register.xlsx")
    (OUT / "expected.json").write_text(json.dumps(EXPECTED, indent=2), encoding="utf-8")
    print("wrote", [p.name for p in OUT.iterdir()])
