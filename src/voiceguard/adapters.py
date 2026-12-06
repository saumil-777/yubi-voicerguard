from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from pydantic import TypeAdapter, ValidationError

_DATETIME_ADAPTER = TypeAdapter(datetime)

_CALL_ID_ALIASES: tuple[str, ...] = (
    "call_id",
    "conversation_id",
    "session_id",
    "id",
    "callId",
)
_CALL_ID_NON_CANONICAL: tuple[str, ...] = (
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
_TURNS_NON_CANONICAL: tuple[str, ...] = (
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

_TURN_NON_CANONICAL_KEYS: frozenset[str] = frozenset(
    {
        "content",
        "message",
        "utterance",
        "role",
        "from",
        "party",
        "ts",
        "time",
        "start_time",
        "created_at",
    }
)

_CANONICAL_SPEAKERS: frozenset[str] = frozenset({"user", "agent", "system"})

_SPEAKER_ALIASES: dict[str, str] = {
    "user": "user",
    "customer": "user",
    "caller": "user",
    "borrower": "user",
    "client": "user",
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

_TOP_NON_CANONICAL_FLAGS: frozenset[str] = frozenset(
    {"consent", "recording_consent", "recording", "transcription"}
)

_TRANSCRIPT_LINE_RE = re.compile(r"^\s*([A-Za-z0-9_ ]+?)\s*[:\-]\s*(.*)$")


@dataclass(frozen=True)
class AdaptResult:
    record: dict
    was_adapted: bool
    dropped_empty_turns: int
    ambiguous: tuple[str, ...]


def _is_aware_dt(dt: datetime) -> bool:
    return dt.tzinfo is not None and dt.utcoffset() is not None


def _coerce_id(value: Any) -> tuple[Any, bool]:
    """Convert non-bool int call_ids to str; return (value, changed)."""
    if type(value) is int:
        return str(value), True
    return value, False


def _norm_id_for_compare(value: Any) -> Any:
    if type(value) is int:
        return ("str", str(value))
    if isinstance(value, str):
        return ("str", value.strip())
    return (type(value), value)


def _norm_text_for_compare(value: Any) -> Any:
    if isinstance(value, str):
        return ("str", value.strip())
    return (type(value), value)


def _adapt_speaker(value: Any) -> tuple[Any, bool]:
    if not isinstance(value, str):
        return value, False
    mapped = _SPEAKER_ALIASES.get(value.strip().lower())
    if mapped is None:
        return value, False
    return mapped, mapped != value


def _norm_speaker_for_compare(value: Any) -> Any:
    if not isinstance(value, str):
        return (type(value), value)
    mapped, _ = _adapt_speaker(value)
    if mapped in _CANONICAL_SPEAKERS:
        return ("str", mapped)
    return ("str", value.strip().lower())


def _timestamps_agree(values: list[Any]) -> bool:
    parsed: list[tuple[bool, datetime]] = []
    for val in values:
        if val is None or isinstance(val, bool):
            return False
        try:
            dt = _DATETIME_ADAPTER.validate_python(val)
        except ValidationError:
            return False
        aware = _is_aware_dt(dt)
        cmp_dt = dt.astimezone(timezone.utc) if aware else dt
        parsed.append((aware, cmp_dt))

    first_aware, first_dt = parsed[0]
    for aware, cmp_dt in parsed[1:]:
        if aware != first_aware or cmp_dt != first_dt:
            return False
    return True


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


def _add_ambiguous(ambiguous: list[str], name: str) -> None:
    if name not in ambiguous:
        ambiguous.append(name)


def _is_fast_path_canonical(raw: dict[str, Any]) -> bool:
    """Return True when raw has zero alias keys, valid canonical speakers, and no empty turns."""
    for k in _CALL_ID_NON_CANONICAL:
        if k in raw:
            return False
    if "call_id" in raw and type(raw["call_id"]) is int:
        return False
    for k in _TURNS_NON_CANONICAL:
        if k in raw:
            return False
    for k in _TOP_NON_CANONICAL_FLAGS:
        if k in raw:
            return False
    for flag in ("consent_obtained", "recording_enabled", "transcription_enabled"):
        if flag in raw and not isinstance(raw[flag], bool):
            return False

    turns = raw.get("turns")
    if isinstance(turns, list):
        for item in turns:
            if not isinstance(item, dict):
                return False
            for k in item:
                if k in _TURN_NON_CANONICAL_KEYS:
                    return False
            sp = item.get("speaker")
            if isinstance(sp, str) and sp not in _CANONICAL_SPEAKERS:
                return False
            txt = item.get("text")
            if isinstance(txt, str) and not txt.strip():
                return False
    elif turns is not None:
        return False

    return True


def _adapt_turn_dict(
    turn: dict[str, Any], ambiguous: list[str]
) -> tuple[dict[str, Any] | None, bool]:
    """Adapt a single turn dict using shallow copy only if modified.

    Returns ``(adapted_turn_or_none_if_empty, changed)``.
    """
    turn_ambiguous = False
    updates: dict[str, Any] = {}
    keys_to_remove: list[str] = []
    changed = False

    # text
    text_keys = [k for k in _TURN_TEXT_ALIASES if k in turn]
    if text_keys:
        if len(text_keys) > 1:
            normed = [_norm_text_for_compare(turn[k]) for k in text_keys]
            if any(x != normed[0] for x in normed[1:]):
                _add_ambiguous(ambiguous, "turn.text")
                turn_ambiguous = True
        if not turn_ambiguous and any(k != "text" for k in text_keys):
            updates["text"] = turn[text_keys[0]]
            keys_to_remove.extend(k for k in text_keys if k != "text")
            changed = True

    # speaker
    sp_keys = [k for k in _TURN_SPEAKER_ALIASES if k in turn]
    if sp_keys:
        if len(sp_keys) > 1:
            normed = [_norm_speaker_for_compare(turn[k]) for k in sp_keys]
            if any(x != normed[0] for x in normed[1:]):
                _add_ambiguous(ambiguous, "turn.speaker")
                turn_ambiguous = True
        if not turn_ambiguous:
            chosen_sp = turn[sp_keys[0]]
            mapped_sp, sp_changed = _adapt_speaker(chosen_sp)
            if any(k != "speaker" for k in sp_keys) or sp_changed:
                updates["speaker"] = mapped_sp
                keys_to_remove.extend(k for k in sp_keys if k != "speaker")
                changed = True

    # timestamp
    ts_keys = [k for k in _TURN_TIMESTAMP_ALIASES if k in turn]
    if ts_keys:
        if len(ts_keys) > 1:
            if not _timestamps_agree([turn[k] for k in ts_keys]):
                _add_ambiguous(ambiguous, "turn.timestamp")
                turn_ambiguous = True
        if not turn_ambiguous and any(k != "timestamp" for k in ts_keys):
            updates["timestamp"] = turn[ts_keys[0]]
            keys_to_remove.extend(k for k in ts_keys if k != "timestamp")
            changed = True

    if turn_ambiguous:
        return None, False

    final_text = updates.get("text", turn.get("text"))
    if isinstance(final_text, str) and not final_text.strip():
        return None, True

    if not changed:
        return turn, False

    out_turn = dict(turn)
    for k in keys_to_remove:
        out_turn.pop(k, None)
    out_turn.update(updates)
    return out_turn, True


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


def adapt_record_checked(raw: dict) -> AdaptResult:
    """Deterministically adapt an input call dict and surface conflicts as ambiguity."""
    if not isinstance(raw, dict):
        return AdaptResult(record=raw, was_adapted=False, dropped_empty_turns=0, ambiguous=())

    if _is_fast_path_canonical(raw):
        return AdaptResult(record=raw, was_adapted=False, dropped_empty_turns=0, ambiguous=())

    out = dict(raw)
    was_adapted = False
    dropped_empty_turns = 0
    ambiguous: list[str] = []

    # 1. call_id (DECISION: if call_id is present, it is authoritative and other ID aliases stay in ignored_fields)
    if "call_id" in out:
        cid_val, cid_changed = _coerce_id(out["call_id"])
        if cid_changed:
            out["call_id"] = cid_val
            was_adapted = True
    else:
        cid_keys = [k for k in _CALL_ID_NON_CANONICAL if k in out]
        if cid_keys:
            normed = [_norm_id_for_compare(out[k]) for k in cid_keys]
            if any(x != normed[0] for x in normed[1:]):
                _add_ambiguous(ambiguous, "call_id")
            else:
                chosen_val, _ = _coerce_id(out[cid_keys[0]])
                for k in cid_keys:
                    out.pop(k, None)
                out["call_id"] = chosen_val
                was_adapted = True

    # 2. turns containers
    present_turn_keys = [k for k in _TURNS_ALIASES if k in out]
    if len(present_turn_keys) > 1:
        _add_ambiguous(ambiguous, "turns")
    elif len(present_turn_keys) == 1:
        t_key = present_turn_keys[0]
        t_val = out[t_key]
        if isinstance(t_val, list):
            if t_key != "turns":
                out.pop(t_key, None)
                was_adapted = True
            adapted_turns: list[dict[str, Any]] = []
            list_ok = True
            for item in t_val:
                if not isinstance(item, dict):
                    list_ok = False
                    break
                adapted_turn, t_changed = _adapt_turn_dict(item, ambiguous)
                if adapted_turn is None and t_changed:
                    dropped_empty_turns += 1
                    was_adapted = True
                elif adapted_turn is not None:
                    adapted_turns.append(adapted_turn)
                    if t_changed:
                        was_adapted = True
            if list_ok and not ambiguous:
                out["turns"] = adapted_turns
        elif isinstance(t_val, str):
            parsed_turns, s_ok, s_dropped = _parse_string_transcript(t_val)
            if s_ok and parsed_turns is not None:
                out.pop(t_key, None)
                out["turns"] = parsed_turns
                dropped_empty_turns += s_dropped
                was_adapted = True

    # 3. flags (canonical key participates in comparison)
    for canonical_flag, flag_aliases in _FLAG_GROUPS:
        f_keys = [k for k in flag_aliases if k in out]
        if not f_keys:
            continue
        parsed_pairs = [_parse_flag(out[k]) for k in f_keys]
        comparable = [(type(val), val) for val, _ in parsed_pairs]
        if len(f_keys) > 1 and any(x != comparable[0] for x in comparable[1:]):
            _add_ambiguous(ambiguous, canonical_flag)
            continue
        chosen_val, val_changed = parsed_pairs[0]
        key_changed = any(k != canonical_flag for k in f_keys)
        if key_changed or val_changed:
            for k in f_keys:
                out.pop(k, None)
            out[canonical_flag] = chosen_val
            was_adapted = True

    if ambiguous:
        return AdaptResult(
            record=raw,
            was_adapted=False,
            dropped_empty_turns=0,
            ambiguous=tuple(ambiguous),
        )

    return AdaptResult(
        record=out,
        was_adapted=was_adapted,
        dropped_empty_turns=dropped_empty_turns,
        ambiguous=(),
    )


def adapt_record_with_stats(raw: dict) -> tuple[dict, bool, int]:
    """Thin wrapper around ``adapt_record_checked`` returning ``(record, was_adapted, dropped_empty_turns)``."""
    res = adapt_record_checked(raw)
    return res.record, res.was_adapted, res.dropped_empty_turns


def adapt_record(raw: dict) -> tuple[dict, bool]:
    """Thin wrapper around ``adapt_record_checked`` returning ``(record, was_adapted)``."""
    res = adapt_record_checked(raw)
    return res.record, res.was_adapted
