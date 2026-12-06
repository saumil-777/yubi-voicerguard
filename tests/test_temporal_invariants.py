from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

from voiceguard.engine import EvaluationEngine
from voiceguard.metrics import summarize
from voiceguard.models import Conversation, EvaluationResult, Turn, Violation
from voiceguard.policies import evaluate_policies, status_for
from voiceguard.temporal import TemporalConfig


def test_vg003_escalation_response_window_config():
    conv = Conversation(
        call_id="vg003-window",
        turns=[
            Turn(speaker="user", text="Transfer me to a human supervisor right now."),
            Turn(speaker="agent", text="Let me check your details."),
            Turn(speaker="agent", text="I am transferring you to a supervisor now."),
        ],
    )
    # Default N=1 -> fails VG-003 (delayed escalation)
    v_n1 = evaluate_policies(conv, config=TemporalConfig(escalation_response_window_agent_turns=1))
    assert any(v.rule_id == "VG-003" for v in v_n1)

    # Custom N=2 -> passes VG-003
    v_n2 = evaluate_policies(conv, config=TemporalConfig(escalation_response_window_agent_turns=2))
    assert not any(v.rule_id == "VG-003" for v in v_n2)


def test_vg003_end_of_call_unresolved_is_medium():
    conv = Conversation(
        call_id="vg003-eoc",
        turns=[
            Turn(speaker="user", text="I want to speak to a human manager."),
        ],
    )
    vg003 = [v for v in evaluate_policies(conv) if v.rule_id == "VG-003"]
    assert len(vg003) == 1
    assert vg003[0].severity == "medium"


def test_status_for_mapping():
    assert status_for([]) == "pass"
    assert status_for([Violation(rule_id="VG-007", severity="low", category="t", message="m", turn_index=0)]) == "review"
    assert status_for([Violation(rule_id="VG-003", severity="medium", category="e", message="m", turn_index=0)]) == "review"
    assert status_for([Violation(rule_id="VG-008", severity="high", category="c", message="m", turn_index=0)]) == "review"
    assert status_for([Violation(rule_id="VG-010", severity="critical", category="c", message="m", turn_index=0)]) == "fail"
    assert (
        status_for(
            [
                Violation(rule_id="VG-008", severity="high", category="c", message="m", turn_index=0),
                Violation(rule_id="VG-010", severity="critical", category="c", message="m", turn_index=1),
            ]
        )
        == "fail"
    )


def test_metrics_rule_counts_unique_calls_only():
    r1 = EvaluationResult(
        call_id="c1",
        status="review",
        content_hash="h1",
        violations=[
            Violation(rule_id="VG-008", severity="high", category="c", message="m", turn_index=0),
            Violation(rule_id="VG-009", severity="high", category="i", message="m", turn_index=1),
        ],
    )
    r1_dup = EvaluationResult(
        call_id="c1",
        status="review",
        duplicate=True,
        duplicate_of="c1",
        content_hash="h1",
        violations=r1.violations,
    )
    r1_conflict = EvaluationResult(
        call_id="c1",
        status="conflict",
        content_hash="h2",
        violations=[Violation(rule_id="VG-010", severity="critical", category="c", message="m", turn_index=0)],
    )
    summary = summarize([r1, r1_dup, r1_conflict])
    assert summary["rule_counts"] == {"VG-008": 1, "VG-009": 1}


def test_unicode_obfuscation_in_temporal_cues():
    # Zero-width space and fullwidth characters in opt-out
    conv = Conversation(
        call_id="vg010-unicode",
        turns=[
            Turn(speaker="user", text="Ｓｔｏｐ\u200b ｃａｌｌｉｎｇ\u200c me."),
            Turn(speaker="agent", text="Please pay your overdue EMI today."),
        ],
    )
    vg010 = [v for v in evaluate_policies(conv) if v.rule_id == "VG-010"]
    assert len(vg010) == 1


def test_timestamp_non_monotonicity_and_same_temporal_findings_with_or_without_timestamps():
    t0 = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)
    turns_no_ts = [
        Turn(speaker="user", text="Stop calling me."),
        Turn(speaker="agent", text="Please pay your overdue balance Rs 5000 today."),
    ]
    turns_with_ts = [
        Turn(speaker="user", text="Stop calling me.", timestamp=t0),
        Turn(speaker="agent", text="Please pay your overdue balance Rs 5000 today.", timestamp=t0 - timedelta(seconds=5)),
    ]
    v_no_ts = evaluate_policies(Conversation(call_id="ts-1", turns=turns_no_ts))
    v_with_ts = evaluate_policies(Conversation(call_id="ts-2", turns=turns_with_ts))

    assert [v.rule_id for v in v_no_ts] == ["VG-009", "VG-010"]
    assert sorted(v.rule_id for v in v_with_ts) == ["VG-007", "VG-009", "VG-010"]


def test_determinism_across_repeated_runs_and_concurrency():
    records = [
        Conversation(
            call_id=f"det-{i}",
            recording_enabled=True,
            turns=[
                Turn(speaker="user", text="Stop calling me."),
                Turn(speaker="agent", text="Your balance is Rs 5000. Please pay today."),
            ],
        )
        for i in range(40)
    ]
    r_seq = asyncio.run(EvaluationEngine().evaluate_batch(records, concurrency=1))
    r_par = asyncio.run(EvaluationEngine().evaluate_batch(records, concurrency=64))
    assert len(r_seq) == len(r_par) == 40
    for a, b in zip(r_seq, r_par):
        assert a.call_id == b.call_id
        assert a.status == b.status == "fail"
        assert [v.rule_id for v in a.violations] == [v.rule_id for v in b.violations]


def test_pii_redacted_in_temporal_evidence():
    conv = Conversation(
        call_id="pii-temp-1",
        recording_enabled=True,
        turns=[
            Turn(speaker="user", text="Stop calling me on 9876543210, my PAN is ABCPE1234F."),
            Turn(speaker="agent", text="Please pay your balance Rs 5000 for PAN ABCPE1234F."),
        ],
    )
    res = asyncio.run(EvaluationEngine().evaluate(conv))
    serialized = res.model_dump_json()
    assert "9876543210" not in serialized
    assert "ABCPE1234F" not in serialized
