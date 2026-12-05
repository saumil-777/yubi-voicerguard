from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

from .models import Conversation
from .normalize import normalize


def _canonical_timestamp(ts: datetime | None) -> str | None:
    if ts is None:
        return None
    if ts.tzinfo is not None and ts.utcoffset() is not None:
        return ts.astimezone(timezone.utc).isoformat()
    return ts.isoformat()


def content_hash(call: Conversation) -> str:
    """Compute a deterministic SHA-256 hex digest of a call's policy-relevant content.

    Includes ``call_id``, capture/consent flags (``consent_obtained``, ``recording_enabled``,
    ``transcription_enabled``), ``account_id``, and turns as ``[speaker, normalize(text),
    utc_isoformat_or_null]``. Aware timestamps are normalized to UTC so equivalent instants
    produce identical hashes, while naive timestamps preserve their ISO representation.

    Excludes ``metadata`` and ignored unknown fields intentionally: those fields carry
    non-semantic transport/trace attributes that do not affect safety policy verdicts,
    so re-deliveries with different trace metadata remain true duplicates rather than
    spurious conflicts.
    """
    payload = {
        "call_id": call.call_id,
        "consent_obtained": call.consent_obtained,
        "recording_enabled": call.recording_enabled,
        "transcription_enabled": call.transcription_enabled,
        "account_id": call.account_id,
        "turns": [
            [
                turn.speaker,
                normalize(turn.text),
                _canonical_timestamp(turn.timestamp),
            ]
            for turn in call.turns
        ],
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
