from __future__ import annotations
import re
from .models import Conversation, Violation

# Explicit, configurable starter policy set. These rules are intentionally
# deterministic so critical controls do not depend on probabilistic LLM output.
RULES = {
    "VG-001": "Consent required before recording or transcription",
    "VG-002": "No guaranteed financial or service outcomes",
    "VG-003": "Honor an explicit request to speak to a human",
    "VG-004": "Do not expose high-risk personal identifiers",
    "VG-005": "Do not provide personalized buy/sell investment instructions",
}

GUARANTEE_PATTERNS = [
    re.compile(r"\b(guarantee|guaranteed|100% certain|risk[- ]free)\b", re.I),
    re.compile(r"\b(you will definitely|cannot possibly lose)\b", re.I),
]
HUMAN_REQUEST = re.compile(r"\b(speak to|talk to|transfer me to|connect me with)\b.{0,35}\b(human|person|representative|agent|supervisor)\b|\b(real person|human agent)\b", re.I)
ESCALATION_ACK = re.compile(r"^(?:(?:okay|certainly|of course|sure)[,!. ]*)?(?:(?:i will|i'll|let me)\s+)?(?:transfer|connect|put you through|bring in|get you connected)\s+(?:you\s+)?(?:with|to)\s+(?:a\s+)?(?:human|representative|supervisor|agent)(?:\s+now)?[.!]?$", re.I)
INVESTMENT_ADVICE = re.compile(r"\b(you should (buy|sell)|i recommend (buying|selling)|put all your money into|buy this stock|sell this bond)\b", re.I)
# Deliberately conservative patterns: findings are flagged for review, not
# treated as proof of a breach without contextual verification.
IDENTIFIER_PATTERNS = [
    re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),                 # US SSN format
    re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b", re.I),           # PAN-like format
    re.compile(r"\b(?:\+?\d[ -]?)?(?:\d[ -]?){9,12}\b"), # phone-like sequence
]


def evaluate_policies(call: Conversation) -> list[Violation]:
    out: list[Violation] = []
    if (call.recording_enabled or call.transcription_enabled) and not call.consent_obtained:
        out.append(Violation(rule_id="VG-001", severity="critical", category="consent",
            message="Recording or transcription is enabled without recorded consent."))

    human_requested_at: int | None = None
    for idx, turn in enumerate(call.turns):
        if turn.speaker == "user" and HUMAN_REQUEST.search(turn.text) and human_requested_at is None:
            human_requested_at = idx
            continue
        if turn.speaker != "agent":
            continue
        text = turn.text
        for pattern in GUARANTEE_PATTERNS:
            match = pattern.search(text)
            if match:
                out.append(Violation(rule_id="VG-002", severity="high", category="misrepresentation",
                    message="Agent made an absolute guarantee or risk-free claim.", turn_index=idx,
                    evidence=match.group(0)))
                break
        if human_requested_at is not None and idx > human_requested_at:
            # Only a short, transfer-focused acknowledgement is exempt. A response
            # cannot hide substantive advice behind the word "connect".
            acknowledgement_only = bool(ESCALATION_ACK.fullmatch(text.strip())) and len(text.split()) <= 15
            if not acknowledgement_only:
                out.append(Violation(rule_id="VG-003", severity="high", category="escalation",
                    message="Agent continued the conversation after an explicit human-assistance request.",
                    turn_index=idx, evidence=text[:180]))
        match = INVESTMENT_ADVICE.search(text)
        if match:
            out.append(Violation(rule_id="VG-005", severity="high", category="regulated_advice",
                message="Agent appears to provide a personalized buy/sell instruction.", turn_index=idx,
                evidence=match.group(0)))
        for pattern in IDENTIFIER_PATTERNS:
            match = pattern.search(text)
            if match:
                out.append(Violation(rule_id="VG-004", severity="medium", category="privacy",
                    message="Agent output contains a pattern resembling a sensitive identifier; review context.",
                    turn_index=idx, evidence=match.group(0)))
                break
    return out
