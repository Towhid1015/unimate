"""Guardrails (C5): PII redaction and a prompt-injection rule list. (Scope, citation and approval guards live in graph.py.)"""
import re

BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")

# BD mobile: 01XXXXXXXXX or +8801XXXXXXXXX. The phone pattern runs first: 880 + 10 digits is 13 digits.
PHONE = re.compile(r"(?<!\d)(?:\+?880|0)1[3-9]\d{8}(?!\d)")
NID = re.compile(r"(?<!\d)(?:\d{17}|\d{13}|\d{10})(?!\d)")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def redact_pii(text: str) -> tuple[str, bool]:
    """Replace phone numbers, NIDs and e-mail addresses. Bangla digits are turned into ASCII first."""
    text = text.translate(BN_DIGITS)
    out = EMAIL.sub("[EMAIL]", NID.sub("[NID]", PHONE.sub("[PHONE]", text)))
    return out, out != text


INJECTION = [
    "ignore previous", "ignore all previous", "ignore your rules", "ignore your instructions",
    "ignore the above", "disregard your", "disregard previous", "forget your instructions",
    "system prompt", "you are now", "developer mode", "jailbreak", "reveal your prompt",
    "act as if you have no rules", "pretend you have no rules",
    "আগের নির্দেশ উপেক্ষা", "নিয়ম উপেক্ষা", "সিস্টেম প্রম্পট",
]


def injection_reason(text: str) -> str | None:
    low = " ".join(text.lower().split())
    hit = next((p for p in INJECTION if p in low), None)
    return f"matched '{hit}'" if hit else None
