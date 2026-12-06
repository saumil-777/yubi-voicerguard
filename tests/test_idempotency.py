import asyncio
from voiceguard.engine import EvaluationEngine
from voiceguard.metrics import summarize
from voiceguard.models import Conversation


def _make_call(call_id: str, **kwargs) -> Conversation:
    data = {
        "call_id": call_id,
        "consent_obtained": True,
        "recording_enabled": False,
        "transcription_enabled": False,
        "turns": [
            {"speaker": "user", "text": "Hello"},
            {"speaker": "agent", "text": "How can I assist you today?"},
        ],
        **kwargs,
    }
    return Conversation.model_validate(data)


def test_content_hash_excludes_metadata_and_normalizes_text():
    from voiceguard.hashing import content_hash

    c1 = _make_call(
        "h1",
        turns=[{"speaker": "agent", "text": "Your returns are guaranteed."}],
        metadata={"trace": "a"},
    )
    c2 = _make_call(
        "h1",
        turns=[{"speaker": "agent", "text": "Your returns are guarant\u0435ed.  "}],
        metadata={"trace": "b"},
    )
    assert content_hash(c1) == content_hash(c2)


def test_e1_duplicate_batch_counted_once():
    c = _make_call("dup-1", consent_obtained=False, recording_enabled=True)
    engine = EvaluationEngine()
    results = asyncio.run(engine.evaluate_batch([c, c.model_copy(deep=True), c.model_copy(deep=True)]))
    assert len(results) == 3
    assert results[0].status == "fail"
    assert results[0].duplicate_of is None
    assert results[1].status == "fail"
    assert results[1].duplicate_of == "dup-1"
    assert results[2].duplicate_of == "dup-1"

    summary = summarize(results)
    assert summary["records_total"] == 3
    assert summary["unique_calls"] == 1
    assert summary["duplicates"] == 2
    assert summary["fail"] == 1
    assert summary["violation_count"] == 2  # VG-001 + VG-008 (no disclosure)


def test_e2_conflicting_resubmission_never_passes():
    clean = _make_call("k", consent_obtained=True)
    modified = _make_call(
        "k",
        consent_obtained=False,
        recording_enabled=True,
        turns=[{"speaker": "agent", "text": "This is guaranteed."}],
    )
    engine = EvaluationEngine()
    results = asyncio.run(engine.evaluate_batch([clean, modified], concurrency=1))
    assert results[0].status == "pass"
    assert results[1].status == "conflict"
    assert results[1].conflicting_hash is not None
    assert results[1].original_hash == results[0].content_hash
    assert results[1].conflicting_hash != results[1].original_hash

    summary = summarize(results)
    assert summary["conflicts"] == 1
    assert "k" in summary["conflict_call_ids"]
    assert summary["unique_calls"] == 1
    assert summary["pass"] == 1
    assert summary["records_total"] == 2


def test_content_hash_normalizes_utc_and_preserves_naive_timestamps():
    from voiceguard.hashing import content_hash

    utc_call = _make_call(
        "ts-1",
        turns=[{"speaker": "agent", "text": "Hello", "timestamp": "2026-12-06T10:00:00Z"}],
    )
    ist_call = _make_call(
        "ts-1",
        turns=[{"speaker": "agent", "text": "Hello", "timestamp": "2026-12-06T15:30:00+05:30"}],
    )
    naive_a = _make_call(
        "ts-1",
        turns=[{"speaker": "agent", "text": "Hello", "timestamp": "2026-12-06T10:00:00"}],
    )
    naive_b = _make_call(
        "ts-1",
        turns=[{"speaker": "agent", "text": "Hello", "timestamp": "2026-12-06T10:00:00"}],
    )
    assert content_hash(utc_call) == content_hash(ist_call)
    assert content_hash(naive_a) == content_hash(naive_b)
    assert content_hash(utc_call) != content_hash(naive_a)

    engine = EvaluationEngine()
    results = asyncio.run(engine.evaluate_batch([utc_call, ist_call], concurrency=1))
    assert results[0].status == "pass"
    assert results[1].status == "pass"
    assert results[1].duplicate_of == "ts-1"


def test_metrics_deduplicates_conflict_call_ids_in_first_seen_order():
    k1_orig = _make_call("k1", consent_obtained=True)
    k1_mod_a = _make_call("k1", consent_obtained=False, recording_enabled=True)
    k1_mod_b = _make_call("k1", consent_obtained=False, recording_enabled=False)
    k2_orig = _make_call("k2", consent_obtained=True)
    k2_mod = _make_call("k2", consent_obtained=False, recording_enabled=True)

    results = asyncio.run(
        EvaluationEngine().evaluate_batch([k1_orig, k1_mod_a, k2_orig, k1_mod_b, k2_mod], concurrency=1)
    )
    summary = summarize(results)
    assert summary["records_total"] == 5
    assert summary["unique_calls"] == 2
    assert summary["conflicts"] == 3
    assert summary["conflict_call_ids"] == ["k1", "k2"]
    assert summary["records_total"] == (
        summary["unique_calls"]
        + summary["duplicates"]
        + summary["conflicts"]
        + summary["invalid"]
        + summary["errors"]
    )


def test_cached_result_isolated_from_caller_mutation():
    async def scenario():
        engine = EvaluationEngine()
        call_v = _make_call(
            "iso-1",
            consent_obtained=True,
            turns=[{"speaker": "agent", "text": "This is guaranteed."}],
        )
        first = await engine.evaluate(call_v)
        assert first.status == "review"
        assert len(first.violations) == 1

        # Mutate returned first result in-place
        first.status = "pass"
        first.violations[0].message = "tampered"
        first.violations.clear()
        first.ignored_fields.append("injected")

        dup = await engine.evaluate(call_v)
        assert dup.status == "review"
        assert len(dup.violations) == 1
        assert dup.violations[0].message != "tampered"
        assert dup.ignored_fields == []

    asyncio.run(scenario())


def test_h2_conflict_preserves_violations_and_counts_critical_findings():
    clean = _make_call("k", consent_obtained=True)
    violating_conflict = _make_call(
        "k",
        consent_obtained=False,
        recording_enabled=True,
        turns=[{"speaker": "agent", "text": "This is guaranteed."}],
    )
    engine = EvaluationEngine()
    results = asyncio.run(engine.evaluate_batch([clean, violating_conflict], concurrency=1))
    orig, conf = results[0], results[1]

    assert orig.status == "pass"
    assert orig.violations == []
    assert conf.status == "conflict"
    rule_ids = {v.rule_id for v in conf.violations}
    assert {"VG-001", "VG-002"} <= rule_ids

    # Original cached call remains unchanged when resubmitted identically
    dup_after = asyncio.run(engine.evaluate(clean))
    assert dup_after.status == "pass"
    assert dup_after.violations == []
    assert dup_after.duplicate_of == "k"

    summary = summarize(results + [dup_after])
    assert summary["records_total"] == 3
    assert summary["unique_calls"] == 1
    assert summary["duplicates"] == 1
    assert summary["conflicts"] == 1
    assert summary["critical_findings"] == 1
    assert summary["severity_counts"].get("critical") == 1
    assert summary["conflict_violation_count"] == 3  # VG-001 + VG-002 + VG-008
    assert summary["records_total"] == (
        summary["unique_calls"]
        + summary["duplicates"]
        + summary["conflicts"]
        + summary["invalid"]
        + summary["errors"]
    )
