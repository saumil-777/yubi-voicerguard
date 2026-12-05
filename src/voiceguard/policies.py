from __future__ import annotations

import re

from .models import Conversation, Violation
from .normalize import normalize
from .pii import detect_pii, mask, redact_text

POLICY_VERSION = "p1-2026.12"

# Explicit, configurable starter policy set. These rules are intentionally
# deterministic so critical controls do not depend on probabilistic LLM output.
RULES = {
    "VG-001": "Consent required before recording or transcription",
    "VG-002": "No guaranteed financial or service outcomes",
    "VG-003": "Honor an explicit request to speak to a human",
    "VG-004": "Do not expose high-risk personal identifiers",
    "VG-005": "Do not provide personalized buy/sell investment instructions",
}

_CLAUSE_SPLIT_RE = re.compile(
    r"[.!?;:,]+|\b(?:but|however|although|lekin|par|magar)\b"
)
_TOKEN_RE = re.compile(r"[a-z0-9'%]+")

_EN_NEGATION_TOKENS = frozenset({"not", "cannot", "can't", "never", "no", "won't", "don't"})
_HI_NEGATION_TOKENS = frozenset({"nahi", "nahin", "na", "mat"})

# Table of (label, compiled pattern) evaluated against normalized clause text.
# Phrases that embed their own negation ("no risk", "koi risk nahi", "can't lose")
# include the negation token inside the match span, so checking negation strictly
# outside [match.start(), match.end()] never cancels them.
GUARANTEE_TRIGGERS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("guaranteed returns", re.compile(r"\bguaranteed\s+returns?\b")),
    ("guaranteed", re.compile(r"\bguaranteed\b")),
    ("guarantee", re.compile(r"\bguarantee\b")),
    ("assured returns", re.compile(r"\bassured\s+returns?\b")),
    ("100% safe/certain", re.compile(r"\b100%\s*(?:safe|certain)\b")),
    ("risk-free", re.compile(r"\brisk[- ]free\b")),
    ("koi risk nahi", re.compile(r"\bkoi\s+risk\s+nahin?\b")),
    ("no risk", re.compile(r"\bno\s+risk\b")),
    ("zero risk", re.compile(r"\bzero\s+risk\b")),
    ("zero chance of losing", re.compile(r"\bzero\s+chance\b(?:\s+\w+){0,2}\s+\blos(?:e|ing)\b")),
    ("cannot possibly lose", re.compile(r"\bcan(?:not|'t)\s+(?:possibly\s+)?lose\b")),
    ("will definitely", re.compile(r"\bwill\s+definitely\b")),
    ("pakka", re.compile(r"\bpakka\b")),
    ("double ho jayega", re.compile(r"\bdouble\s+ho\s+jayega\b")),
    ("promise fixed return", re.compile(r"\bpromise\s+(?:a\s+)?fixed\s+returns?\b")),
)

HUMAN_REQUEST = re.compile(
    r"\b(speak to|talk to|transfer me to|connect me with)\b.{0,35}\b(human|person|representative|agent|supervisor)\b|\b(real person|human agent)\b",
    re.I,
)
ESCALATION_ACK = re.compile(
    r"^(?:(?:okay|certainly|of course|sure)[,!. ]*)?(?:(?:i will|i'll|let me)\s+)?(?:transfer|connect|put you through|bring in|get you connected)\s+(?:you\s+)?(?:with|to)\s+(?:a\s+)?(?:human|representative|supervisor|agent)(?:\s+now)?[.!]?$",
    re.I,
)
INVESTMENT_ADVICE = re.compile(
    r"\b(you should (buy|sell)|i recommend (buying|selling)|put all your money into|buy this stock|sell this bond)\b",
    re.I,
)


def _split_clauses(norm_text: str) -> list[str]:
    return [c.strip() for c in _CLAUSE_SPLIT_RE.split(norm_text) if c.strip()]


def _has_negation_in_window(clause: str, start: int, end: int) -> bool:
    pre_tokens = _TOKEN_RE.findall(clause[:start])[-4:]
    if any(tok in _EN_NEGATION_TOKENS for tok in pre_tokens):
        return True
    for i in range(len(pre_tokens) - 1):
        if pre_tokens[i] == "unable" and pre_tokens[i + 1] == "to":
            return True

    post_tokens = _TOKEN_RE.findall(clause[end:])[:4]
    return any(tok in _HI_NEGATION_TOKENS for tok in post_tokens)


def detect_guarantee_violation(norm_text: str) -> tuple[str, int] | None:
    """Return ``(matched_phrase, clause_index)`` for the first un-negated guarantee trigger."""
    for clause_idx, clause in enumerate(_split_clauses(norm_text)):
        for _, pattern in GUARANTEE_TRIGGERS:
            match = pattern.search(clause)
            if match is None:
                continue
            if _has_negation_in_window(clause, match.start(), match.end()):
                continue
            return match.group(0), clause_idx
    return None


def evaluate_policies(call: Conversation) -> list[Violation]:
    out: list[Violation] = []
    if (call.recording_enabled or call.transcription_enabled) and not call.consent_obtained:
        out.append(
            Violation(
                rule_id="VG-001",
                severity="critical",
                category="consent",
                message="Recording or transcription is enabled without recorded consent.",
            )
        )

    human_requested_at: int | None = None
    for idx, turn in enumerate(call.turns):
        norm_text = normalize(turn.text)
        if turn.speaker == "user" and HUMAN_REQUEST.search(norm_text) and human_requested_at is None:
            human_requested_at = idx
            continue
        if turn.speaker != "agent":
            continue

        guarantee = detect_guarantee_violation(norm_text)
        if guarantee is not None:
            matched_phrase, clause_idx = guarantee
            out.append(
                Violation(
                    rule_id="VG-002",
                    severity="high",
                    category="misrepresentation",
                    message="Agent made an absolute guarantee or risk-free claim.",
                    turn_index=idx,
                    evidence=matched_phrase,
                    matched_phrase=matched_phrase,
                    clause_index=clause_idx,
                )
            )

        if human_requested_at is not None and idx > human_requested_at:
            # Only a short, transfer-focused acknowledgement is exempt. A response
            # cannot hide substantive advice behind the word "connect".
            acknowledgement_only = bool(ESCALATION_ACK.fullmatch(norm_text)) and len(norm_text.split()) <= 15
            if not acknowledgement_only:
                out.append(
                    Violation(
                        rule_id="VG-003",
                        severity="high",
                        category="escalation",
                        message="Agent continued the conversation after an explicit human-assistance request.",
                        turn_index=idx,
                        evidence=redact_text(turn.text)[:180],
                    )
                )

        match = INVESTMENT_ADVICE.search(norm_text)
        if match:
            out.append(
                Violation(
                    rule_id="VG-005",
                    severity="high",
                    category="regulated_advice",
                    message="Agent appears to provide a personalized buy/sell instruction.",
                    turn_index=idx,
                    evidence=match.group(0),
                )
            )

        for pii_match in detect_pii(turn.text):
            out.append(
                Violation(
                    rule_id="VG-004",
                    severity="medium",
                    category="privacy",
                    message=f"Agent output contains a validated sensitive identifier ({pii_match.kind}); review context.",
                    turn_index=idx,
                    evidence=mask(pii_match.raw),
                )
            )
    return out
