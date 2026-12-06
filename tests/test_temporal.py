import asyncio
import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from pydantic import ValidationError

from voiceguard.engine import EvaluationEngine
from voiceguard.io import load_jsonl
from voiceguard.metrics import summarize
from voiceguard.models import Conversation, Turn
from voiceguard.normalize import normalize
from voiceguard.pii import is_valid_luhn, is_valid_verhoeff, mask, redact_text


def _eval_timestamps(timestamps):
    c = Conversation.model_validate(
        {
            "call_id": "ts-test",
            "consent_obtained": True,
            "recording_enabled": False,
            "transcription_enabled": False,
            "turns": [
                {"speaker": "user" if i % 2 == 0 else "agent", "text": f"Turn {i}", "timestamp": ts}
                for i, ts in enumerate(timestamps)
            ],
        }
    )
    return asyncio.run(EvaluationEngine().evaluate(c))


def test_all_naive_timestamps():
    ok = _eval_timestamps(["2026-12-06T10:00:00", "2026-12-06T10:01:00"])
    assert ok.status == "pass"

    dec = _eval_timestamps(["2026-12-06T10:05:00", "2026-12-06T10:01:00"])
    assert any(v.rule_id == "VG-007" for v in dec.violations)
    assert dec.status == "review"


def test_all_aware_timestamps_offsets_equal_and_decreasing():
    # Equal instants with different offsets (10:00Z == 15:30+05:30)
    eq = _eval_timestamps(["2026-12-06T10:00:00Z", "2026-12-06T15:30:00+05:30"])
    assert eq.status == "pass"

    # Strictly increasing across offsets (10:00Z < 15:31+05:30)
    inc = _eval_timestamps(["2026-12-06T10:00:00Z", "2026-12-06T15:31:00+05:30"])
    assert inc.status == "pass"

    # Strictly decreasing across offsets (10:00Z > 15:29+05:30)
    dec = _eval_timestamps(["2026-12-06T10:00:00Z", "2026-12-06T15:29:00+05:30"])
    assert any(v.rule_id == "VG-007" for v in dec.violations)


def test_mixed_naive_and_aware_timestamps_rejected():
    with pytest.raises(ValidationError):
        Conversation.model_validate(
            {
                "call_id": "mixed-ts",
                "consent_obtained": True,
                "turns": [
                    {"speaker": "user", "text": "Hi", "timestamp": "2026-12-06T10:00:00Z"},
                    {"speaker": "agent", "text": "Hello", "timestamp": "2026-12-06T10:01:00"},
                ],
            }
        )

    # Also test engine defense-in-depth when constructed bypassing validators
    c_construct = Conversation.model_construct(
        call_id="mixed-construct",
        turns=[
            Turn.model_construct(speaker="user", text="Hi", timestamp=datetime(2026, 12, 6, 10, 0, tzinfo=timezone.utc)),
            Turn.model_construct(speaker="agent", text="Hello", timestamp=datetime(2026, 12, 6, 10, 1)),
        ],
        consent_obtained=True,
        recording_enabled=False,
        transcription_enabled=False,
    )
    res = asyncio.run(EvaluationEngine().evaluate(c_construct))
    assert res.status == "invalid"


def test_missing_timestamps_interspersed():
    ok = _eval_timestamps(["2026-12-06T10:00:00Z", None, "2026-12-06T10:05:00Z"])
    assert ok.status == "pass"

    dec = _eval_timestamps(["2026-12-06T10:05:00Z", None, "2026-12-06T10:01:00Z"])
    assert any(v.rule_id == "VG-007" for v in dec.violations)


def test_jsonl_batch_temporal_isolation(tmp_path: Path):
    p = tmp_path / "temporal.jsonl"
    lines = [
        json.dumps(
            {
                "call_id": "t-ok-1",
                "consent_obtained": True,
                "turns": [
                    {"speaker": "user", "text": "Hi", "timestamp": "2026-12-06T10:00:00Z"},
                    {"speaker": "agent", "text": "Hello", "timestamp": "2026-12-06T10:01:00Z"},
                ],
            }
        ),
        json.dumps(
            {
                "call_id": "t-mixed",
                "consent_obtained": True,
                "turns": [
                    {"speaker": "user", "text": "Hi", "timestamp": "2026-12-06T10:00:00Z"},
                    {"speaker": "agent", "text": "Hello", "timestamp": "2026-12-06T10:01:00"},
                ],
            }
        ),
        json.dumps(
            {
                "call_id": "t-malformed-ts",
                "consent_obtained": True,
                "turns": [{"speaker": "user", "text": "Hi", "timestamp": "not-a-timestamp"}],
            }
        ),
        json.dumps(
            {
                "call_id": "t-ok-2",
                "consent_obtained": True,
                "turns": [
                    {"speaker": "user", "text": "Hi", "timestamp": "2026-12-06T10:00:00"},
                    {"speaker": "agent", "text": "Hello", "timestamp": "2026-12-06T10:00:00"},
                ],
            }
        ),
    ]
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")

    records = load_jsonl(p)
    results = asyncio.run(EvaluationEngine().evaluate_batch(records))
    assert [r.status for r in results] == ["pass", "invalid", "invalid", "pass"]
    summary = summarize(results)
    assert summary["records_total"] == 4
    assert summary["unique_calls"] == 2
    assert summary["invalid"] == 2


def test_property_normalization_idempotence_and_temporal_and_pii_invariants():
    rng = random.Random(2026)
    alphabet = list("abcdeABCDE\u0430\u0435\u043e\u0391\u0392\u200b\u200c\u2019\u2018\u02bc\uff07 \t\n!?")
    for _ in range(200):
        s = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 40)))
        once = normalize(s)
        assert normalize(once) == once

    # Property: non-decreasing aware timestamps across random offsets never trigger VG-007
    base = datetime(2026, 12, 6, 10, 0, tzinfo=timezone.utc)
    for trial in range(50):
        t0 = base + timedelta(seconds=rng.randint(0, 1000))
        t1 = t0 + timedelta(seconds=rng.randint(0, 1000))
        off0 = timezone(timedelta(minutes=rng.choice([0, 330, -240])))
        off1 = timezone(timedelta(minutes=rng.choice([0, 330, -240])))
        res = _eval_timestamps([t0.astimezone(off0).isoformat(), t1.astimezone(off1).isoformat()])
        assert not any(v.rule_id == "VG-007" for v in res.violations), f"trial {trial}"

    # Property: non-decimal Unicode numerics never crash Luhn/Verhoeff
    non_decimal = ["\u00b2", "\u00b3", "\u2074", "\u2460", "\u00bd", "\u2160", "\u2164"]
    for _ in range(50):
        s = "".join(rng.choice(non_decimal) for _ in range(rng.randint(1, 18)))
        assert is_valid_luhn(s) is False
        assert is_valid_verhoeff(s) is False

    # Property: valid generated Luhn card is always redacted
    for _ in range(30):
        prefix = "4" + "".join(str(rng.randint(0, 9)) for _ in range(14))
        for chk in "0123456789":
            cand = prefix + chk
            if is_valid_luhn(cand):
                red = redact_text(f"Card {cand} stored")
                assert cand not in red
                assert mask(cand) in red
                break
