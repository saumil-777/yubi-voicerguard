from __future__ import annotations

import copy
import re
from typing import Any

_CALL_ID_ALIASES: tuple[str, ...] = (
    "call_id",
    "conversation_id",
    "session_id",
    "id",
    "callId",
)

_TURNS_ALIASES: tuple[str, ...] = (
    "turns",
    "transcript",
    "messages",
    "conversation",
    "utterances",
)

_TURN_TEXT_ALIASES: tuple[str, ...] = ("text", "content", "message", "utterance")
_TURN_SPEAKER_ALIASES: tuple[str, ...] = ("speaker", "role", "from", "party")
_TURN_TIMESTAMP_ALIASES: tuple[str, ...] = (
    "timestamp",
    "ts",
    "time",
    "start_time",
    "created_at",
)

_SPEAKER_ALIASES: dict[str, str] = {
    "user": "user",
    "customer": "user",
    "caller": "user",
    "borrower": "user",
    "client": "user",
    "human": "user",
    "cx": "user",
    "agent": "agent",
    "assistant": "agent",
    "bot": "agent",
    "ai": "agent",
    "voice_agent": "agent",
    "voiceagent": "agent",
    "model": "agent",
    "system": "system",
    "ivr": "system",
    "platform": "system",
}

_FLAG_GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("consent_obtained", ("consent_obtained", "consent", "recording_consent")),
    ("recording_enabled", ("recording_enabled", "recording")),
    ("transcription_enabled", ("transcription_enabled", "transcription")),
)

_TRANSCRIPT_LINE_RE = re.compile(r"^\s*([A-Za-z0-9_ ]+?)\s*[:\-]\s*(.*)$")


def _norm_id_for_compare(value: Any) -> Any:
    if isinstance(value, str):
        return value.strip()
    return value


def _parse_flag(value: Any) -> tuple[Any, bool]:
    """Return (parsed_value, changed). Leaves unparseable values unchanged."""
    if isinstance(value, bool):
        return value, False
    if type(value) is int and value in (0, 1):
        return bool(value), True
    if isinstance(value, str):
        low = value.strip().lower()
        if low in {"true", "yes", "1"}:
            return True, True
        if low in {"false", "no", "0"}:
            return False, True
    return value, False


def _resolve_alias_group(
    source: dict[str, Any],
    canonical_key: str,
    aliases: tuple[str, ...],
    *,
    normalizer=None,
) -> tuple[bool, Any, bool, list[str]]:
    """Resolve an alias group from source dict.

    Returns ``(ok, value, changed, keys_to_remove)``. ``ok`` is False when multiple
    aliases are present with differing values.
    """
    present = [k for k in aliases if k in source]
    if not present:
        return True, None, False, []

    values = [source[k] for k in present]
    if normalizer is not None:
        comparable = [normalizer(v) for v in values]
    else:
        comparable = values

    first_cmp = comparable[0]
    for other_cmp in comparable[1:]:
        if other_cmp != first_cmp or type(other_cmp) is not type(first_cmp):
            return False, None, False, []

    chosen = values[0]
    changed = any(k != canonical_key for k in present)
    return True, chosen, changed, present


def _adapt_speaker(value: Any) -> tuple[Any, bool]:
    if not isinstance(value, str):
        return value, False
    mapped = _SPEAKER_ALIASES.get(value.strip().lower())
    if mapped is None:
        return value, False
    return mapped, mapped != value


def _adapt_turn_dict(turn: dict[str, Any]) -> tuple[dict[str, Any] | None, bool, bool]:
    """Adapt a single turn dict.

    Returns ``(adapted_turn_or_none_if_empty, ok, changed)``.
    """
    out = copy.deepcopy(turn)
    changed = False

    for canonical_key, aliases in (
        ("text", _TURN_TEXT_ALIASES),
        ("speaker", _TURN_SPEAKER_ALIASES),
        ("timestamp", _TURN_TIMESTAMP_ALIASES),
    ):
        ok, val, key_changed, present = _resolve_alias_group(out, canonical_key, aliases)
        if not ok:
            return None, False, False
        if present:
            for k in present:
                out.pop(k, None)
            out[canonical_key] = val
            if key_changed:
                changed = True

    if "speaker" in out:
        sp, sp_changed = _adapt_speaker(out["speaker"])
        out["speaker"] = sp
        if sp_changed:
            changed = True

    if "text" in out and isinstance(out["text"], str) and not out["text"].strip():
        return None, True, True

    return out, True, changed


def _parse_string_transcript(text: str) -> tuple[list[dict[str, Any]] | None, bool, int]:
    """Parse line-based string transcript. Returns ``(turns_or_none, ok, dropped)``."""
    turns: list[dict[str, Any]] = []
    dropped = 0
    for line in text.splitlines():
        if not line.strip():
            continue
        match = _TRANSCRIPT_LINE_RE.match(line)
        if match is None:
            return None, False, 0
        raw_speaker, raw_text = match.group(1), match.group(2)
        if not raw_text.strip():
            dropped += 1
            continue
        sp, _ = _adapt_speaker(raw_speaker)
        turns.append({"speaker": sp, "text": raw_text.strip()})
    return turns, True, dropped


def adapt_record_with_stats(raw: dict) -> tuple[dict, bool, int]:
    """Deterministically adapt an input call dict to canonical Conversation schema.

    Never mutates ``raw`` and never raises on dict input. Returns
    ``(canonical_dict, was_adapted, dropped_empty_turns)``.
    """
    if not isinstance(raw, dict):
        return raw, False, 0

    out = copy.deepcopy(raw)
    was_adapted = False
    dropped_empty_turns = 0

    # 1. call_id aliases
    ok, cid_val, cid_changed, cid_keys = _resolve_alias_group(
        out, "call_id", _CALL_ID_ALIASES, normalizer=_norm_id_for_compare
    )
    if not ok:
        return copy.deepcopy(raw), False, 0
    if cid_keys:
        for k in cid_keys:
            out.pop(k, None)
        out["call_id"] = cid_val
        if cid_changed:
            was_adapted = True

    # 2. turns aliases (list of dicts or string transcript)
    present_turn_keys = [k for k in _TURNS_ALIASES if k in out]
    if len(present_turn_keys) > 1:
        return copy.deepcopy(raw), False, 0
    if len(present_turn_keys) == 1:
        t_key = present_turn_keys[0]
        t_val = out.pop(t_key)
        if t_key != "turns":
            was_adapted = True
        if isinstance(t_val, list):
            adapted_turns: list[dict[str, Any]] = []
            for item in t_val:
                if not isinstance(item, dict):
                    return copy.deepcopy(raw), False, 0
                adapted_turn, t_ok, t_changed = _adapt_turn_dict(item)
                if not t_ok:
                    return copy.deepcopy(raw), False, 0
                if adapted_turn is None:
                    dropped_empty_turns += 1
                    was_adapted = True
                else:
                    adapted_turns.append(adapted_turn)
                    if t_changed:
                        was_adapted = True
            out["turns"] = adapted_turns
        elif isinstance(t_val, str):
            parsed_turns, s_ok, s_dropped = _parse_string_transcript(t_val)
            if not s_ok or parsed_turns is None:
                return copy.deepcopy(raw), False, 0
            out["turns"] = parsed_turns
            dropped_empty_turns += s_dropped
            was_adapted = True
        else:
            return copy.deepcopy(raw), False, 0

    # 3. flags
    for canonical_flag, flag_aliases in _FLAG_GROUPS:
        ok, flag_raw, f_key_changed, f_keys = _resolve_alias_group(
            out, canonical_flag, flag_aliases, normalizer=lambda v: _parse_flag(v)[0]
        )
        if not ok:
            return copy.deepcopy(raw), False, 0
        if f_keys:
            for k in f_keys:
                out.pop(k, None)
            parsed_flag, f_val_changed = _parse_flag(flag_raw)
            out[canonical_flag] = parsed_flag
            if f_key_changed or f_val_changed:
                was_adapted = True

    return out, was_adapted, dropped_empty_turns


def adapt_record(raw: dict) -> tuple[dict, bool]:
    """Deterministically adapt an input call dict to canonical Conversation schema."""
    canonical, was_adapted, _ = adapt_record_with_stats(raw)
    return canonical, was_adapted
