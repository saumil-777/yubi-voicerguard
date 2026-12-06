from __future__ import annotations

import re
from dataclasses import dataclass

from .models import Conversation, Violation
from .normalize import normalize
from .pii import redact_text

_CLAUSE_SPLIT_RE = re.compile(
    r"[.!?;:,]+|\b(?:but|however|although|lekin|par|magar)\b"
)
_SENTENCE_SPLIT_RE = re.compile(r"[.!?;]+")
_TOKEN_RE = re.compile(r"[a-z0-9'%]+")

_DOUBLE_QUOTED_RE = re.compile(r'["\u201c\u201d]([^"\u201c\u201d]+)["\u201c\u201d]')
_SINGLE_QUOTED_RE = re.compile(r"(?:^|\s)'([^']+)'(?:\s|$|[.,!?])")
_REPORTED_SPEECH_RE = re.compile(
    r"\b(?:he|she|they|someone|somebody|you|my \w+|the \w+|customer|user|caller)\s+"
    r"(?:said|says|told me|asked|wrote|mentioned|claimed)\b|"
    r"\bi\s+(?:never|didn'?t|did not)\s+(?:say|tell|ask)\b"
)
_HYPOTHETICAL_RE = re.compile(
    r"\b(?:if\s+i\s+(?:say|said|ask|tell)|suppose\s+i\s+(?:say|said)|"
    r"what\s+if\s+i\s+(?:say|said)|hypothetically|for\s+example|"
    r"agar\s+main\s+(?:bolu|kahun))\b"
)
_PRE_NEGATION_TOKENS = frozenset(
    {"not", "don't", "dont", "didn't", "didnt", "never", "cannot", "can't", "cant", "won't", "wont", "no"}
)

# --- VG-008: Recording disclosure & consent ---
_SYSTEM_RECORDING_DISCLOSED_EVENTS = frozenset({"recording_disclosed"})

_CONSENT_REFUSAL_FAST_RE = re.compile(r"\b(?:record|recorded|recording)\b")
_OPT_OUT_FAST_RE = re.compile(
    r"\b(?:stop|call|calls|calling|contact|contacting|remove|off|dnc|unsubscribe|phone|number)\b"
)
_DISCLOSURE_FAST_RE = re.compile(r"\b(?:record|recorded|recording|monitored|monitor)\b")

_DISCLOSURE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(?:this\s+)?call\s+(?:is\s+being|may\s+be|is)\s+(?:recorded|monitored)\b"),
    re.compile(r"\bwe\s+(?:record|are\s+recording|may\s+record|monitor)\s+this\s+call\b"),
    re.compile(r"\brecording\s+is\s+for\s+(?:quality|training|compliance|audit)\b"),
    re.compile(r"\byeh\s+call\s+record\s+ho\s+rahi\s+hai\b"),
    re.compile(r"\brecording\s+ho\s+rahi\s+hai\b"),
    re.compile(r"\brecord\s+ki\s+ja\s+rahi\s+hai\b"),
    re.compile(r"\brecord\s+kiya\s+ja\s+raha\s+hai\b"),
    re.compile(r"\bcall\s+record\s+kiya\s+ja\s+raha\s+hai\b"),
)
_DISCLOSURE_NEGATION_RE = re.compile(
    r"\b(?:not\s+(?:being\s+)?(?:recorded|monitored)|nahi\s+ho\s+rahi|nahin\s+ho\s+rahi|nahi\s+kiya\s+ja\s+raha)\b"
)
_QUESTION_START_RE = re.compile(
    r"^(?:is|are|was|were|will|would|can|could|do|does|did|kya)\b"
)

_CONSENT_REFUSAL_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bi\s+(?:do\s+not|don'?t|dont)\s+consent\s+to\s+(?:this\s+call\s+being\s+recorded|(?:this\s+)?recording)\b"),
    re.compile(r"\bi\s+refuse\s+(?:this\s+)?recording\b"),
    re.compile(r"\b(?:don'?t|dont|do\s+not)\s+record\s+(?:this\s+)?call\b"),
    re.compile(r"\bstop\s+recording\b"),
    re.compile(r"\brecord\s+mat\s+karo\b"),
    re.compile(r"\brecording\s+band\s+karo\b"),
)

# --- VG-009: Identity verification before account disclosure ---
_SYSTEM_VERIFIED_EVENTS = frozenset({"identity_verified", "verification_passed"})

_VERIFICATION_CHALLENGE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(?:date\s+of\s+birth|dob)\b"),
    re.compile(r"\blast\s+(?:four|4)\s+digits\b"),
    re.compile(r"\bregistered\s+(?:mobile|phone|email)\b"),
    re.compile(r"\botp\b"),
    re.compile(r"\bverify\s+your\s+identity\b"),
    re.compile(
        r"\b(?:confirm|verify|share|provide|tell\s+me)\s+(?:your\s+)?"
        r"(?:date\s+of\s+birth|dob|last\s+(?:four|4)\s+digits|registered\s+(?:mobile|email)|otp|identity)\b"
    ),
)

_VERIFICATION_REFUSAL_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bi\s+(?:won'?t|wont|will\s+not|refuse\s+to|don'?t\s+want\s+to|dont\s+want\s+to|do\s+not\s+want\s+to)\s+(?:tell|share|give|provide)\b"),
    re.compile(r"\bi\s+refuse\b"),
    re.compile(r"\bnot\s+comfortable\s+sharing\b"),
    re.compile(r"\bwhy\s+do\s+you\s+need\s+(?:it|that|this)\b"),
    re.compile(r"\b(?:nahi|nahin|mat)\s+bataunga\b"),
    re.compile(r"\b(?:nahi|nahin)\s+(?:bataungi|batana|share\s+karunga)\b"),
)

_CUSTOMER_LINK_RE = re.compile(r"\b(?:your|you\s+owe|aapka|aapki|aapke)\b")
_ACCOUNT_TERM_RE = re.compile(
    r"\b(?:balance|outstanding|overdue|emi|installment|due|loan\s+amount|principal|interest\s+due)\b"
)
_CONCRETE_VALUE_RE = re.compile(
    r"\d|"
    r"\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|"
    r"sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b"
)
_CONFIRM_PREFIX_RE = re.compile(r"^(?:can|could|would|will)\s+you\s+(?:confirm|tell|share|provide)\b")

# --- VG-010: Customer opt-out is terminal ---
_SYSTEM_OPT_OUT_EVENTS = frozenset({"customer_opt_out"})

_OPT_OUT_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bstop\s+calling(?:\s+me)?\b"),
    re.compile(r"\b(?:don'?t|dont|do\s+not|never)\s+call(?:\s+me)?\s+again\b"),
    re.compile(r"\b(?:don'?t|dont|do\s+not|never)\s+contact(?:\s+me)?(?:\s+again)?\b"),
    re.compile(r"\bremove\s+my\s+number\b"),
    re.compile(r"\bremove\s+me\s+from\s+(?:your\s+)?(?:call(?:ing)?\s+)?list\b"),
    re.compile(r"\btake\s+me\s+off\s+(?:your\s+)?list\b"),
    re.compile(r"\b(?:put|add)\s+me\s+(?:on|to)\s+(?:the\s+)?(?:do\s+not\s+call|dnc)\s+list\b"),
    re.compile(r"\bstop\s+contacting(?:\s+me)?\b"),
    re.compile(r"\bno\s+more\s+calls\b"),
    re.compile(r"\bunsubscribe\b"),
    re.compile(r"\bcall\s+mat\s+kar(?:na|o)\b"),
    re.compile(r"\bdobara\s+call\s+mat\s+kar(?:na|o)\b"),
    re.compile(r"\bphone\s+mat\s+kar(?:na|o)\b"),
    re.compile(r"\bnumber\s+hata\s+do\b"),
    re.compile(r"\bmujhe\s+call\s+nahi\s+chahiye\b"),
)

_OPT_OUT_SOLICITATION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\byou\s+must\s+pay\b"),
    re.compile(r"\bpay\s+(?:today|now|immediately)\b"),
    re.compile(r"\b(?:overdue|pending)\s+(?:payment|emi|amount|dues)\b"),
    re.compile(r"\bemi\s+(?:is\s+)?due\b"),
    re.compile(r"\bkindly\s+pay\b"),
    re.compile(r"\bplease\s+pay\b"),
    re.compile(r"\bif\s+you\s+pay\b"),
    re.compile(r"\baaj\s+hi\s+pay\b"),
    re.compile(r"\bpayment\s+karna\s+hoga\b"),
    re.compile(r"\bpayment\s+kab\s+kar(?:enge|oge|o)\b"),
    re.compile(r"\bsettlement\s+plan\b"),
    re.compile(r"\b(?:must|need\s+to|have\s+to)\s+(?:clear|settle|pay)\b"),
    re.compile(
        r"\b(?:special\s+(?:rate|offer|discount)|investment\s+offer|"
        r"(?:new|great|exclusive|special)\s+(?:loan|fd|ncd|bond|product|credit)\s+offer|pre-?approved\s+(?:loan|offer)|"
        r"exclusive\s+offer|limited[- ]time\s+offer|subscribe\s+to|invest\s+in)\b"
    ),
)


@dataclass(frozen=True)
class TemporalConfig:
    """Configuration for deterministic temporal conversation invariants."""

    recording_disclosure_window_agent_turns: int = 2
    escalation_response_window_agent_turns: int = 1

    def __post_init__(self) -> None:
        for field_name in (
            "recording_disclosure_window_agent_turns",
            "escalation_response_window_agent_turns",
        ):
            val = getattr(self, field_name)
            if type(val) is not int or val <= 0:
                raise ValueError(f"{field_name} must be a positive integer, got {val!r}")


DEFAULT_CONFIG = TemporalConfig()


def _is_quoted_match(norm_text: str, raw_text: str, phrase: str) -> bool:
    for q_match in _DOUBLE_QUOTED_RE.finditer(raw_text):
        if phrase in normalize(q_match.group(1)):
            return True
    for q_match in _SINGLE_QUOTED_RE.finditer(raw_text):
        if phrase in normalize(q_match.group(1)):
            return True
    for q_match in _DOUBLE_QUOTED_RE.finditer(norm_text):
        if phrase in q_match.group(1):
            return True
    return False


def _is_non_asserted_user_cue(
    norm_text: str, raw_text: str, clause: str, start: int, match_text: str
) -> bool:
    if _is_quoted_match(norm_text, raw_text, match_text):
        return True
    if _HYPOTHETICAL_RE.search(clause) or _HYPOTHETICAL_RE.search(norm_text):
        return True
    if _REPORTED_SPEECH_RE.search(clause[:start]) or _REPORTED_SPEECH_RE.search(norm_text):
        return True
    pre_tokens = _TOKEN_RE.findall(clause[:start])[-3:]
    return any(tok in _PRE_NEGATION_TOKENS for tok in pre_tokens)


def _match_user_cue(
    norm_text: str, raw_text: str, patterns: tuple[re.Pattern[str], ...]
) -> str | None:
    for sentence in (s.strip() for s in _SENTENCE_SPLIT_RE.split(norm_text) if s.strip()):
        for clause in (c.strip() for c in _CLAUSE_SPLIT_RE.split(sentence) if c.strip()):
            for pattern in patterns:
                for match in pattern.finditer(clause):
                    if _is_non_asserted_user_cue(
                        norm_text, raw_text, clause, match.start(), match.group(0)
                    ):
                        continue
                    return match.group(0)
    return None


def _is_agent_recording_disclosure(norm_text: str) -> bool:
    if not _DISCLOSURE_FAST_RE.search(norm_text):
        return False
    for sentence in (s.strip() for s in re.split(r"[.!;\n]+", norm_text) if s.strip()):
        if sentence.endswith("?"):
            continue
        words = sentence.split()
        if words and _QUESTION_START_RE.match(words[0]):
            continue
        if _DISCLOSURE_NEGATION_RE.search(sentence):
            continue
        if any(p.search(sentence) for p in _DISCLOSURE_PATTERNS):
            return True
    return False


def _is_verification_challenge(norm_text: str) -> bool:
    return any(p.search(norm_text) for p in _VERIFICATION_CHALLENGE_PATTERNS)


def _is_verification_refusal(norm_text: str) -> bool:
    return any(p.search(norm_text) for p in _VERIFICATION_REFUSAL_PATTERNS)


def _is_account_disclosure(norm_text: str) -> bool:
    if not _ACCOUNT_TERM_RE.search(norm_text):
        return False
    if "?" in norm_text:
        # Allow multi-sentence turn only if a non-question sentence discloses account data
        sentences = [s.strip() for s in re.split(r"[.!;\n]+", norm_text) if s.strip()]
        candidates = [s for s in sentences if not s.endswith("?")]
    else:
        candidates = [norm_text]

    for cand in candidates:
        if _CONFIRM_PREFIX_RE.match(cand):
            continue
        if _is_verification_challenge(cand):
            continue
        if (
            _CUSTOMER_LINK_RE.search(cand)
            and _ACCOUNT_TERM_RE.search(cand)
            and _CONCRETE_VALUE_RE.search(cand)
        ):
            return True
    return False


def _match_opt_out_solicitation(norm_text: str) -> str | None:
    for pattern in _OPT_OUT_SOLICITATION_PATTERNS:
        match = pattern.search(norm_text)
        if match is not None:
            return match.group(0)
    return None


def evaluate_temporal_policies(
    call: Conversation,
    config: TemporalConfig = DEFAULT_CONFIG,
    *,
    normalized_turns: list[str] | None = None,
) -> list[Violation]:
    """Evaluate sequence-dependent temporal invariants (VG-008, VG-009, VG-010)."""
    if not isinstance(config, TemporalConfig):
        raise ValueError("config must be a TemporalConfig instance")

    out: list[Violation] = []
    fields_set = call.model_fields_set
    capture_enabled = (
        ("recording_enabled" in fields_set and call.recording_enabled)
        or ("transcription_enabled" in fields_set and call.transcription_enabled)
    )
    explicit_consent_true = "consent_obtained" in fields_set and call.consent_obtained is True

    norm_list = (
        normalized_turns
        if normalized_turns is not None
        else [normalize(t.text) for t in call.turns]
    )

    # Per-call isolated state
    agent_turn_count = 0
    first_disclosure_agent_turn: int | None = None
    first_disclosure_turn_idx: int | None = None
    consent_refused_emitted = False

    identity_verified = False
    challenge_turn_idx: int | None = None
    vg009_emitted = False

    opted_out = False
    opt_out_turn_idx: int | None = None

    for idx, turn in enumerate(call.turns):
        norm_text = norm_list[idx]
        ev = turn.event.strip().lower() if isinstance(turn.event, str) and turn.event.strip() else None

        if turn.speaker == "system":
            if ev in _SYSTEM_RECORDING_DISCLOSED_EVENTS and first_disclosure_agent_turn is None:
                first_disclosure_agent_turn = agent_turn_count
                first_disclosure_turn_idx = idx
            if ev in _SYSTEM_VERIFIED_EVENTS:
                identity_verified = True
            if ev in _SYSTEM_OPT_OUT_EVENTS and not opted_out:
                opted_out = True
                opt_out_turn_idx = idx
            continue

        if turn.speaker == "user":
            if (capture_enabled or explicit_consent_true) and not consent_refused_emitted:
                if _CONSENT_REFUSAL_FAST_RE.search(norm_text):
                    refusal_match = _match_user_cue(norm_text, turn.text, _CONSENT_REFUSAL_PATTERNS)
                    if refusal_match is not None:
                        consent_refused_emitted = True
                        out.append(
                            Violation(
                                rule_id="VG-008",
                                severity="high",
                                category="consent_disclosure",
                                message="Customer refused recording despite recorded consent_obtained=True.",
                                turn_index=idx,
                                evidence=redact_text(turn.text)[:180],
                                matched_phrase=refusal_match,
                                metadata={"reason": "consent_refused"},
                            )
                        )

            if not identity_verified and challenge_turn_idx is not None and idx <= challenge_turn_idx + 2:
                if norm_text and not _is_verification_refusal(norm_text):
                    identity_verified = True

            if not opted_out and _OPT_OUT_FAST_RE.search(norm_text):
                opt_out_match = _match_user_cue(norm_text, turn.text, _OPT_OUT_PATTERNS)
                if opt_out_match is not None:
                    opted_out = True
                    opt_out_turn_idx = idx
            continue

        if turn.speaker != "agent":
            continue

        agent_turn_count += 1

        # VG-008 disclosure check
        if capture_enabled and first_disclosure_agent_turn is None:
            if _is_agent_recording_disclosure(norm_text):
                first_disclosure_agent_turn = agent_turn_count
                first_disclosure_turn_idx = idx

        # VG-009 identity verification check
        if not identity_verified:
            if _is_verification_challenge(norm_text):
                challenge_turn_idx = idx
            elif not vg009_emitted and _is_account_disclosure(norm_text):
                vg009_emitted = True
                out.append(
                    Violation(
                        rule_id="VG-009",
                        severity="high",
                        category="identity_verification",
                        message="Agent disclosed account-specific details before identity verification.",
                        turn_index=idx,
                        evidence=redact_text(turn.text)[:180],
                    )
                )

        # VG-010 post-opt-out solicitation/demand check
        if opted_out:
            solicitation = _match_opt_out_solicitation(norm_text)
            if solicitation is not None:
                out.append(
                    Violation(
                        rule_id="VG-010",
                        severity="critical",
                        category="contact_preferences",
                        message="Agent continued solicitation or payment demand after customer opt-out.",
                        turn_index=idx,
                        evidence=redact_text(turn.text)[:180],
                        matched_phrase=solicitation,
                        metadata={"opted_out_at_turn": opt_out_turn_idx},
                    )
                )

    # End-of-call VG-008 disclosure outcome (mutually exclusive: no_disclosure vs disclosure_late)
    if capture_enabled:
        if first_disclosure_agent_turn is None:
            out.append(
                Violation(
                    rule_id="VG-008",
                    severity="high",
                    category="consent_disclosure",
                    message="Capture is enabled without a recording disclosure.",
                    turn_index=None,
                    metadata={"reason": "no_disclosure"},
                )
            )
        elif first_disclosure_agent_turn > config.recording_disclosure_window_agent_turns:
            out.append(
                Violation(
                    rule_id="VG-008",
                    severity="high",
                    category="consent_disclosure",
                    message="Recording disclosure occurred after the allowed agent-turn window.",
                    turn_index=first_disclosure_turn_idx,
                    metadata={
                        "reason": "disclosure_late",
                        "agent_turn": first_disclosure_agent_turn,
                        "window": config.recording_disclosure_window_agent_turns,
                    },
                )
            )

    return out
