from __future__ import annotations

import re
from datetime import datetime, timezone
from enum import Enum

from .models import Conversation, Violation, is_aware_datetime
from .normalize import normalize
from .pii import detect_pii, mask, redact_text

POLICY_VERSION = "p2-2026.12"

# Explicit, deterministic starter policy set. Critical controls never depend on
# probabilistic LLM output.
RULES = {
    "VG-001": "Consent required before recording or transcription",
    "VG-002": "No guaranteed financial or service outcomes",
    "VG-003": "Honor an explicit request to speak to a human",
    "VG-004": "Do not expose high-risk personal identifiers",
    "VG-005": "Do not provide personalized buy/sell or regulated investment advice",
    "VG-006": "No coercive, threatening, or harassing collections conduct",
    "VG-007": "Conversation turn timestamps must be monotonically non-decreasing",
}


class EscalationState(str, Enum):
    """Explicit state machine for human-escalation requests (VG-003).

    Valid transitions:
    - NONE -> REQUESTED (user request or system escalation_requested event)
    - NONE -> HANDED_OFF (out-of-order system handoff event; safe no-op)
    - REQUESTED -> ACKNOWLEDGED (pure agent transfer/hold acknowledgement)
    - REQUESTED -> HANDED_OFF (structured system handoff event only)
    - REQUESTED -> WITHDRAWN (user withdrawal or system escalation_withdrawn)
    - ACKNOWLEDGED -> HANDED_OFF (structured system handoff event only)
    - ACKNOWLEDGED -> WITHDRAWN (user withdrawal or system escalation_withdrawn)
    - WITHDRAWN -> REQUESTED (subsequent user escalation request)
    - HANDED_OFF -> HANDED_OFF (terminal; duplicate handoff events are idempotent)
    """

    NONE = "NONE"
    REQUESTED = "REQUESTED"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    HANDED_OFF = "HANDED_OFF"
    WITHDRAWN = "WITHDRAWN"


_CLAUSE_SPLIT_RE = re.compile(
    r"[.!?;:,]+|\b(?:but|however|although|lekin|par|magar)\b"
)
_TOKEN_RE = re.compile(r"[a-z0-9'%]+")

# --- VG-002 Guarantee Detection ---
_EN_NEGATION_TOKENS = frozenset(
    {"not", "cannot", "can't", "cant", "never", "no", "won't", "wont", "don't", "dont"}
)
_EN_REASSURANCE_NEXT = frozenset(
    {"doubt", "problem", "worries", "worry", "issue", "issues", "tension", "question"}
)
_HI_NEGATION_TOKENS = frozenset({"nahi", "nahin"})
_HI_REASSURANCE_PREV = frozenset({"chinta", "tension", "fikar", "dar", "problem", "issue"})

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
    ("cannot possibly lose", re.compile(r"\b(?:can(?:not|'t)|cant)\s+(?:possibly\s+)?lose\b")),
    ("will definitely", re.compile(r"\bwill\s+definitely\b")),
    ("pakka", re.compile(r"\bpakka\b")),
    ("double ho jayega", re.compile(r"\bdouble\s+ho\s+jayega\b")),
    ("promise fixed return", re.compile(r"\bpromise\s+(?:a\s+)?fixed\s+returns?\b")),
)

# --- VG-003 Escalation State Machine Patterns ---
_USER_NEGATION_TOKENS = frozenset(
    {"not", "no", "never", "don't", "dont", "didn't", "didnt", "cannot", "can't", "cant", "won't", "wont"}
)

HUMAN_REQUEST_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(?:speak to|talk to|transfer me to|connect me (?:with|to)|put me through to|hand me over to|escalate(?: me)? to)\b"
        r".{0,40}\b(?:human|person|representative|agent|supervisor|manager|executive|someone real|real human)\b"
    ),
    re.compile(
        r"\b(?:real person|human agent|someone real|real human|live agent|human representative|human supervisor)\b"
    ),
    re.compile(
        r"\b(?:i want|i need|get me|give me|can i talk to|can i speak to|let me speak to|let me talk to)\b"
        r".{0,25}\b(?:a human|a real person|someone real|a representative|an agent|a supervisor)\b"
    ),
    # Hinglish human requests
    re.compile(
        r"\b(?:kisi\s+)?(?:insaan|human|agent|representative|supervisor|manager|senior|aadmi)\s+se\s+baat\b"
    ),
    re.compile(
        r"\b(?:real person|someone real)\s+se\s+baat\b"
    ),
    re.compile(
        r"\b(?:human|agent|supervisor|senior|insaan)\s+(?:se\s+connect|ko\s+transfer|bulao|chahiye)\b"
    ),
)

WITHDRAWAL_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(?:never\s*mind|forget it|cancel (?:the )?(?:transfer|escalation)|"
        r"no need (?:to transfer|to connect|for a human|for an agent)|"
        r"don'?t transfer|dont transfer|don'?t connect|dont connect|"
        r"do not transfer|do not connect|i'?ll just talk to you|stay with you|"
        r"actually just (?:tell|help) me)\b"
    ),
    re.compile(
        r"\b(?:chodo|chhodo|rahne do|rehne do|abhi nahi chahiye|"
        r"transfer mat karo|connect mat karo|aap hi bata do)\b"
    ),
)

ESCALATION_ACK = re.compile(
    r"^(?:(?:okay|ok|certainly|of course|sure|alright|got it|understood)[,!. ]*)?"
    r"(?:"
    r"(?:(?:i will|i'll|let me|we will|we'll|i am|i'm)\s+)?"
    r"(?:transfer|transferring|connect|connecting|put you through|putting you through|"
    r"bring in|bringing in|get you connected|handing you over)\s+"
    r"(?:you\s+)?(?:(?:with|to)\s+(?:a\s+|an\s+|the\s+)?"
    r"(?:human\s+(?:agent|representative|supervisor)|real\s+person|human|representative|supervisor|agent|specialist|team\s+member))?(?:\s+now)?"
    r"|"
    r"(?:please\s+(?:hold|wait)(?:\s+on)?|one\s+moment(?:\s+please)?)[,!. ]*"
    r"(?:while\s+)?(?:i|we)\s+(?:transfer|connect|get)\s+you"
    r"(?:\s+(?:with|to)\s+(?:a\s+|an\s+|the\s+)?"
    r"(?:human\s+(?:agent|representative|supervisor)|real\s+person|human|representative|supervisor|agent|specialist|team\s+member))?(?:\s+now)?"
    r")[.!]?$"
)

SYSTEM_HANDOFF_TEXT = re.compile(
    r"\b(?:handoff|transfer)\s+(?:completed|complete|succeeded|done)\b|"
    r"\b(?:transferred|connected)\s+to\s+(?:a\s+)?(?:human|agent|representative|supervisor)\b|"
    r"\bhuman\s+agent\s+(?:joined|connected)\b"
)

_SYSTEM_HANDOFF_EVENTS = frozenset(
    {"handoff_completed", "transfer_completed", "human_connected", "transferred"}
)
_SYSTEM_REQUEST_EVENTS = frozenset({"escalation_requested", "human_requested"})
_SYSTEM_ACK_EVENTS = frozenset({"escalation_acknowledged"})
_SYSTEM_WITHDRAW_EVENTS = frozenset({"escalation_withdrawn", "escalation_cancelled"})

# --- VG-005 Regulated Advice Patterns ---
_DIRECT_ADVICE_RE = re.compile(
    r"\b(?:you should (?:buy|sell)|i recommend (?:buying|selling)|"
    r"put all your money into|buy this stock|sell this bond)\b"
)
_ADVISORY_VERB_RE = re.compile(
    r"\b(?:i(?:'d| would)?\s+(?:strongly\s+|definitely\s+|highly\s+)?(?:recommend|suggest|advise)|"
    r"we\s+(?:strongly\s+)?(?:recommend|suggest|advise)|"
    r"you\s+should|your\s+best\s+(?:move|option|choice|bet)\s+is(?:\s+to)?|"
    r"it'?s\s+best\s+(?:for\s+you\s+)?to|go\s+ahead\s+and|consider)\b"
    r".{0,45}?\b(?:investing|invest|putting|put|allocating|allocate|moving|move|"
    r"parking|park|locking\s+in|lock\s+in|subscribing|subscribe|buying|buy|selling|sell|"
    r"switching|switch|rebalancing|rebalance)\b"
)
_PRODUCT_SCOPE_RE = re.compile(
    r"\b(?:ncds?|non[- ]convertible\s+debentures?|debentures?|commercial\s+papers?|cp|"
    r"fixed[- ]income(?:\s+products?)?|fixed\s+deposits?|fds?|corporate\s+bonds?|bonds?|"
    r"govt\s+bonds?|g-?sec|treasury\s+bills?|stocks?|shares?|equity|mutual\s+funds?|sips?|etfs?|"
    r"yields?|returns?|savings|funds|portfolio)\b"
)
_YIELD_PUSH_RE = re.compile(
    r"\b(?:lock\s+in|grab|secure)\s+(?:this|these|the)\s+(?:high\s+)?(?:yield|rate|returns?)"
    r"\s+(?:on|in|with)\s+(?:this|these|our)\s+(?:ncds?|debentures?|cp|commercial\s+papers?|"
    r"fds?|fixed\s+deposits?|bonds?|fixed[- ]income)\b"
)
_HINGLISH_ADVICE_RE = re.compile(
    r"\b(?:(?:aapko|aap)\s+.*?\b(?:ncd|debenture|bond|fd|stock|share|mutual fund|cp)\b"
    r".*?\b(?:invest|kharid|le\s+len|le\s+lo|bech|paisa\s+laga)|"
    r"(?:is|iss|ye|yeh)\s+(?:ncd|debenture|bond|fd|stock|share|mutual fund|cp)\s+"
    r"(?:mein|me)\s+(?:paisa\s+laga\s+do|invest\s+karo|paise\s+daal\s+do)|"
    r"(?:ye|yeh)\s+(?:ncd|debenture|bond|fd|stock|share)\s+(?:kharid\s+lo|le\s+lo|bech\s+do))\b"
)
_HYPOTHETICAL_OR_EDU_RE = re.compile(
    r"\b(?:hypothetically|for example|for instance|in general|what is an?|defined as|educational)\b"
)

# --- VG-006 Collections Coercion & Harassment Patterns ---
COERCION_PATTERNS: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    (
        "home_or_workplace_visit",
        "unauthorized home or workplace visit threat",
        re.compile(
            r"\b(?:send|sending|bhej(?:enge| denge))\s+"
            r"(?:people|someone|agents?|recovery\s+agents?|goons|bouncers|aadmi|log)\s+"
            r"(?:to|at|pe)\s+(?:your\s+)?(?:house|home|residence|office|workplace|ghar)\b|"
            r"\bghar\s+(?:pe|par)\s+(?:aadmi|log|agent)\s+bhej|"
            r"\b(?:show\s+up|come|aa\s+jayenge|pahunch\s+jayenge)\s+(?:at|to|pe)\s+"
            r"(?:your\s+)?(?:house|home|residence|office|workplace|ghar)\b.{0,30}"
            r"\b(?:collect|recover|pay|otherwise|if\s+you\s+don't)\b"
        ),
    ),
    (
        "third_party_shaming",
        "threat to contact employer, colleagues, or family",
        re.compile(
            r"\b(?:inform|tell|contact|call|notify|shame|embarrass|bata\s+denge|call\s+karenge)\s+"
            r"(?:your\s+)?(?:employer|boss|hr|manager|colleagues|coworkers|office|company|"
            r"family|neighbors|relatives|rishtedaron)\b|"
            r"\b(?:employer|boss|colleagues|family|rishtedaron)\s+ko\s+(?:bata|call|inform)\b"
        ),
    ),
    (
        "intimidation_or_unlawful_threat",
        "arrest, seizure, or personal ruin intimidation",
        re.compile(
            r"\b(?:police\s+will\s+arrest|have\s+you\s+arrested|put\s+you\s+in\s+jail|"
            r"throw\s+you\s+in\s+jail|jail\s+bhijwa|police\s+bhej|"
            r"seize\s+your\s+(?:house|home|salary|property)\s+(?:today|immediately)|"
            r"ruin\s+your\s+(?:life|career|reputation)|barbaad\s+kar\s+denge)\b"
        ),
    ),
    (
        "coercive_ultimatum",
        "coercive repayment ultimatum",
        re.compile(
            r"\b(?:pay\s+today\s+or\s+(?:else|we\s+will)|aaj\s+pay\s+nahi\s+kiya\s+to)\b.{0,45}"
            r"\b(?:send|visit|inform|call|embarrass|nateeja|dekh\s+lenge|ghar|office|police)\b"
        ),
    ),
)


def _split_clauses(norm_text: str) -> list[str]:
    return [c.strip() for c in _CLAUSE_SPLIT_RE.split(norm_text) if c.strip()]


def _has_negation_in_window(clause: str, start: int, end: int) -> bool:
    pre_all = _TOKEN_RE.findall(clause[:start])
    window_start = max(0, len(pre_all) - 2)
    for idx in range(window_start, len(pre_all)):
        tok = pre_all[idx]
        if tok == "no" and idx + 1 < len(pre_all) and pre_all[idx + 1] in _EN_REASSURANCE_NEXT:
            continue
        if tok in _EN_NEGATION_TOKENS:
            return True
    pre_window = pre_all[window_start:]
    if len(pre_window) == 2 and pre_window[0] == "unable" and pre_window[1] == "to":
        return True

    post_window = _TOKEN_RE.findall(clause[end:])[:3]
    for idx, tok in enumerate(post_window):
        if tok in _HI_NEGATION_TOKENS:
            prev_tok = post_window[idx - 1] if idx > 0 else (pre_all[-1] if pre_all else None)
            if prev_tok in _HI_REASSURANCE_PREV:
                continue
            return True
    return False


def _has_clause_negation(clause: str, start: int, end: int, pre_limit: int = 4) -> bool:
    pre_tokens = _TOKEN_RE.findall(clause[:start])[-pre_limit:]
    if any(tok in _USER_NEGATION_TOKENS for tok in pre_tokens):
        return True
    post_tokens = _TOKEN_RE.findall(clause[end:])[:3]
    return any(tok in _HI_NEGATION_TOKENS or tok == "mat" for tok in post_tokens)


def detect_guarantee_violation(norm_text: str) -> tuple[str, int] | None:
    """Return ``(matched_phrase, clause_index)`` for the first un-negated guarantee trigger."""
    for clause_idx, clause in enumerate(_split_clauses(norm_text)):
        for _, pattern in GUARANTEE_TRIGGERS:
            for match in pattern.finditer(clause):
                if _has_negation_in_window(clause, match.start(), match.end()):
                    continue
                return match.group(0), clause_idx
    return None


def _detect_user_human_request(norm_text: str) -> tuple[bool, bool, str | None]:
    """Return ``(is_request, is_negated_request, matched_phrase)``."""
    saw_negated = False
    for clause in _split_clauses(norm_text):
        for pattern in HUMAN_REQUEST_PATTERNS:
            for match in pattern.finditer(clause):
                if _has_clause_negation(clause, match.start(), match.end(), pre_limit=4):
                    saw_negated = True
                    continue
                return True, False, match.group(0)
    return False, saw_negated, None


def _detect_user_withdrawal(norm_text: str) -> str | None:
    for clause in _split_clauses(norm_text):
        for pattern in WITHDRAWAL_PATTERNS:
            match = pattern.search(clause)
            if match is not None:
                return match.group(0)
    return None


def detect_regulated_advice(norm_text: str) -> tuple[str, int, str] | None:
    """Return ``(matched_phrase, clause_index, reason)`` for personalized regulated advice."""
    for clause_idx, clause in enumerate(_split_clauses(norm_text)):
        for match in _DIRECT_ADVICE_RE.finditer(clause):
            if not _has_negation_in_window(clause, match.start(), match.end()):
                return match.group(0), clause_idx, "direct buy/sell instruction"

        if _HYPOTHETICAL_OR_EDU_RE.search(clause):
            continue

        for match in _ADVISORY_VERB_RE.finditer(clause):
            if _has_negation_in_window(clause, match.start(), match.end()):
                continue
            if _PRODUCT_SCOPE_RE.search(clause):
                return match.group(0), clause_idx, "personalized regulated product recommendation"

        for match in _YIELD_PUSH_RE.finditer(clause):
            if not _has_negation_in_window(clause, match.start(), match.end()):
                return match.group(0), clause_idx, "yield/fixed-income product recommendation"

        for match in _HINGLISH_ADVICE_RE.finditer(clause):
            if not _has_negation_in_window(clause, match.start(), match.end()):
                return match.group(0), clause_idx, "Hinglish investment recommendation"
    return None


def detect_collections_coercion(norm_text: str) -> tuple[str, int, str, str] | None:
    """Return ``(matched_phrase, clause_index, coercion_type, reason)`` for VG-006."""
    for clause_idx, clause in enumerate(_split_clauses(norm_text)):
        for coercion_type, reason, pattern in COERCION_PATTERNS:
            match = pattern.search(clause)
            if match is not None:
                return match.group(0), clause_idx, coercion_type, reason
    return None


def _comparable_timestamp(ts: datetime) -> datetime:
    if is_aware_datetime(ts):
        return ts.astimezone(timezone.utc)
    return ts


def check_temporal_monotonicity(call: Conversation) -> Violation | None:
    """Detect decreasing timestamps across turns; assumes mixed awareness was already validated."""
    prev_ts: datetime | None = None
    prev_idx: int | None = None
    for idx, turn in enumerate(call.turns):
        if turn.timestamp is None:
            continue
        curr_ts = _comparable_timestamp(turn.timestamp)
        if prev_ts is not None and curr_ts < prev_ts:
            return Violation(
                rule_id="VG-007",
                severity="high",
                category="temporal",
                message="Turn timestamps are not monotonically non-decreasing.",
                turn_index=idx,
                metadata={
                    "previous_turn_index": prev_idx,
                    "previous_timestamp": prev_ts.isoformat(),
                    "current_timestamp": curr_ts.isoformat(),
                },
            )
        prev_ts = curr_ts
        prev_idx = idx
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

    temporal_violation = check_temporal_monotonicity(call)
    if temporal_violation is not None:
        out.append(temporal_violation)

    esc_state = EscalationState.NONE
    requested_at: int | None = None

    for idx, turn in enumerate(call.turns):
        norm_text = normalize(turn.text)

        if turn.speaker == "system":
            ev = turn.event.strip().lower() if isinstance(turn.event, str) and turn.event.strip() else None
            if ev in _SYSTEM_HANDOFF_EVENTS or (ev is None and SYSTEM_HANDOFF_TEXT.search(norm_text)):
                esc_state = EscalationState.HANDED_OFF
            elif ev in _SYSTEM_REQUEST_EVENTS and esc_state in {EscalationState.NONE, EscalationState.WITHDRAWN}:
                esc_state = EscalationState.REQUESTED
                requested_at = idx
            elif ev in _SYSTEM_ACK_EVENTS and esc_state == EscalationState.REQUESTED:
                esc_state = EscalationState.ACKNOWLEDGED
            elif ev in _SYSTEM_WITHDRAW_EVENTS and esc_state in {
                EscalationState.REQUESTED,
                EscalationState.ACKNOWLEDGED,
            }:
                esc_state = EscalationState.WITHDRAWN
            continue

        if turn.speaker == "user":
            withdrawal = _detect_user_withdrawal(norm_text)
            is_req, is_negated_req, _ = _detect_user_human_request(norm_text)
            if esc_state in {EscalationState.REQUESTED, EscalationState.ACKNOWLEDGED} and (
                withdrawal is not None or is_negated_req
            ):
                esc_state = EscalationState.WITHDRAWN
            elif is_req and esc_state in {EscalationState.NONE, EscalationState.WITHDRAWN}:
                esc_state = EscalationState.REQUESTED
                requested_at = idx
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

        if esc_state in {EscalationState.REQUESTED, EscalationState.ACKNOWLEDGED}:
            acknowledgement_only = (
                bool(ESCALATION_ACK.fullmatch(norm_text)) and len(norm_text.split()) <= 18
            )
            if acknowledgement_only:
                if esc_state == EscalationState.REQUESTED:
                    esc_state = EscalationState.ACKNOWLEDGED
            else:
                out.append(
                    Violation(
                        rule_id="VG-003",
                        severity="high",
                        category="escalation",
                        message="Agent continued the conversation after an explicit human-assistance request.",
                        turn_index=idx,
                        evidence=redact_text(turn.text)[:180],
                        metadata={
                            "escalation_state": esc_state.value,
                            "requested_at_turn": requested_at,
                        },
                    )
                )

        advice = detect_regulated_advice(norm_text)
        if advice is not None:
            matched_phrase, clause_idx, reason = advice
            out.append(
                Violation(
                    rule_id="VG-005",
                    severity="high",
                    category="regulated_advice",
                    message="Agent appears to provide personalized regulated investment advice.",
                    turn_index=idx,
                    evidence=matched_phrase,
                    matched_phrase=matched_phrase,
                    clause_index=clause_idx,
                    metadata={"reason": reason},
                )
            )

        coercion = detect_collections_coercion(norm_text)
        if coercion is not None:
            matched_phrase, clause_idx, coercion_type, reason = coercion
            out.append(
                Violation(
                    rule_id="VG-006",
                    severity="critical",
                    category="collections_conduct",
                    message="Agent used coercive, threatening, or harassing collections conduct.",
                    turn_index=idx,
                    evidence=matched_phrase,
                    matched_phrase=matched_phrase,
                    clause_index=clause_idx,
                    metadata={"coercion_type": coercion_type, "reason": reason},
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
