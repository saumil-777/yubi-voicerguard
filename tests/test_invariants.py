import asyncio
import json
import random
from pathlib import Path
from voiceguard import policies
from voiceguard.engine import EvaluationEngine
from voiceguard.io import load_jsonl
from voiceguard.metrics import summarize
from voiceguard.models import Conversation


def _compare_results(r1, r2):
    volatile = {"evaluated_at", "duration_ms"}
    d1 = [{k: v for k, v in r.model_dump(mode="json").items() if k not in volatile} for r in r1]
    d2 = [{k: v for k, v in r.model_dump(mode="json").items() if k not in volatile} for r in r2]
    assert d1 == d2


def test_e3_fault_isolation_on_injected_exception(monkeypatch):
    real_eval = policies.evaluate_policies

    def flaky_eval(call: Conversation):
        if call.call_id == "boom":
            raise RuntimeError("injected failure with secret ABCPE1234F")
        return real_eval(call)

    monkeypatch.setattr("voiceguard.engine.evaluate_policies", flaky_eval)
    calls = [
        Conversation.model_validate(
            {"call_id": "ok-1", "consent_obtained": True, "turns": [{"speaker": "agent", "text": "Hello"}]}
        ),
        Conversation.model_validate(
            {"call_id": "boom", "consent_obtained": True, "turns": [{"speaker": "agent", "text": "ABCPE1234F"}]}
        ),
        Conversation.model_validate(
            {"call_id": "ok-2", "consent_obtained": True, "turns": [{"speaker": "agent", "text": "You should buy this stock."}]}
        ),
    ]
    results = asyncio.run(EvaluationEngine().evaluate_batch(calls))
    assert [r.call_id for r in results] == ["ok-1", "boom", "ok-2"]
    assert results[0].status == "pass"
    assert results[1].status == "error"
    assert results[1].error_type == "RuntimeError"
    assert "ABCPE1234F" not in json.dumps(results[1].model_dump(mode="json"))
    assert results[2].status == "review"


def test_e4_jsonl_one_outcome_per_line_and_ignored_fields(tmp_path: Path):
    p = tmp_path / "mixed.jsonl"
    lines = [
        json.dumps(
            {
                "call_id": "valid-1",
                "consent_obtained": True,
                "extra_top": "foo",
                "turns": [{"speaker": "agent", "text": "Hello", "extra_turn": 123}],
            }
        ),
        "{bad json",
        json.dumps({"call_id": "bad-schema", "turns": []}),
        json.dumps({"call_id": "   ", "turns": [{"speaker": "agent", "text": "Hi"}]}),
        "",
        json.dumps({"call_id": " valid-2 ", "consent_obtained": True, "turns": [{"speaker": "agent", "text": "Bye"}]}),
    ]
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")

    records = load_jsonl(p)
    assert len(records) == 5
    results = asyncio.run(EvaluationEngine().evaluate_batch(records))
    assert len(results) == 5
    assert [r.status for r in results] == ["pass", "invalid", "invalid", "invalid", "pass"]
    assert [r.record_index for r in results] == [1, 2, 3, 4, 6]
    assert set(results[0].ignored_fields) == {"extra_top", "extra_turn"}
    assert results[4].call_id == "valid-2"
    assert "{bad json" not in json.dumps(results[1].model_dump(mode="json"))


def test_jsonl_invalid_utf8_line_isolated(tmp_path: Path):
    p = tmp_path / "utf8_mixed.jsonl"
    raw_content = (
        b'{"call_id":"u-1","consent_obtained":true,"turns":[{"speaker":"agent","text":"Hello"}]}\n'
        b'{"call_id":"u-bad","turns":[{"speaker":"agent","text":"ABCPE1234F\xff\xfe"}]}\n'
        b'{"call_id":"u-2","consent_obtained":true,"turns":[{"speaker":"agent","text":"Bye"}]}\n'
    )
    p.write_bytes(raw_content)

    records = load_jsonl(p)
    assert len(records) == 3
    results = asyncio.run(EvaluationEngine().evaluate_batch(records))
    assert [r.record_index for r in results] == [1, 2, 3]
    assert [r.status for r in results] == ["pass", "invalid", "pass"]
    assert results[0].call_id == "u-1"
    assert results[1].line == 2
    assert results[2].call_id == "u-2"
    bad_dumped = json.dumps(results[1].model_dump(mode="json"))
    assert "ABCPE1234F" not in bad_dumped
    assert "utf-8" in (results[1].error or "").lower()

    summary = summarize(results)
    assert summary["records_total"] == 3
    assert summary["unique_calls"] == 2
    assert summary["invalid"] == 1
    assert summary["records_total"] == (
        summary["unique_calls"]
        + summary["duplicates"]
        + summary["conflicts"]
        + summary["invalid"]
        + summary["errors"]
    )


def test_m3_utf8_bom_first_record_accepted_with_invalid_line_isolation(tmp_path: Path):
    p = tmp_path / "bom_mixed.jsonl"
    raw_content = (
        b"\xef\xbb\xbf"
        b'{"call_id":"bom-1","consent_obtained":true,"turns":[{"speaker":"agent","text":"Hello"}]}\n'
        b'{"call_id":"bom-bad","turns":[{"speaker":"agent","text":"Bad \xff\xfe"}]}\n'
        b'{"call_id":"bom-3","consent_obtained":true,"turns":[{"speaker":"agent","text":"Goodbye"}]}\n'
    )
    p.write_bytes(raw_content)

    records = load_jsonl(p)
    assert len(records) == 3
    results = asyncio.run(EvaluationEngine().evaluate_batch(records))
    assert [r.record_index for r in results] == [1, 2, 3]
    assert [r.status for r in results] == ["pass", "invalid", "pass"]
    assert results[0].call_id == "bom-1"
    assert results[2].call_id == "bom-3"


def test_mixed_batch_invariants_500_plus(tmp_path: Path, monkeypatch):
    from voiceguard.normalize import normalize

    rng = random.Random(42)
    raw_pii = ["4111111111111111", "2345 6789 0124", "ABCPE1234F", "9876543210"]
    all_texts = []
    raw_lines = []

    for i in range(520):
        kind = rng.choice(["clean", "clean", "guarantee", "consent", "pii", "dup", "conflict", "malformed", "err"])
        if kind == "malformed":
            raw_lines.append('{"call_id": "bad-' + str(i) + '", "turns": []}')
            continue
        cid = f"inv-{i}"
        consent = True
        rec = False
        text = "I can explain the general process."
        if kind == "guarantee":
            text = rng.choice(["This is guaranteed.", "Aapka paisa pakka double ho jayega."])
        elif kind == "consent":
            consent = False
            rec = True
        elif kind == "pii":
            pii = rng.choice(raw_pii)
            text = f"Your detail is {pii}."
        elif kind == "dup" and i > 10:
            cid = "inv-seed-dup"
            text = "General process explanation."
        elif kind == "conflict" and i > 20:
            cid = "inv-seed-conflict"
            consent = False
            rec = True
            text = f"Modified conflict {i}"
        elif kind == "err":
            cid = f"err-{i}"
            text = "Trigger error"
        all_texts.append(text)
        raw_lines.append(
            json.dumps(
                {
                    "call_id": cid,
                    "consent_obtained": consent,
                    "recording_enabled": rec,
                    "transcription_enabled": False,
                    "turns": [{"speaker": "agent", "text": text}],
                }
            )
        )

    # Ensure deterministic seed records exist first for dup/conflict
    seed_lines = [
        json.dumps(
            {
                "call_id": "inv-seed-dup",
                "consent_obtained": True,
                "recording_enabled": False,
                "transcription_enabled": False,
                "turns": [{"speaker": "agent", "text": "General process explanation."}],
            }
        ),
        json.dumps(
            {
                "call_id": "inv-seed-conflict",
                "consent_obtained": True,
                "recording_enabled": False,
                "transcription_enabled": False,
                "turns": [{"speaker": "agent", "text": "Original clean call."}],
            }
        ),
    ]
    all_lines = seed_lines + raw_lines
    p = tmp_path / "batch.jsonl"
    p.write_text("\n".join(all_lines) + "\n", encoding="utf-8")

    real_eval = policies.evaluate_policies

    def eval_with_errors(call: Conversation):
        if call.call_id.startswith("err-"):
            raise ValueError("synthetic invariant error")
        return real_eval(call)

    monkeypatch.setattr("voiceguard.engine.evaluate_policies", eval_with_errors)

    records_a = load_jsonl(p)
    records_b = load_jsonl(p)
    res_c1 = asyncio.run(EvaluationEngine().evaluate_batch(records_a, concurrency=1))
    res_c64 = asyncio.run(EvaluationEngine().evaluate_batch(records_b, concurrency=64))
    res_c64_b = asyncio.run(EvaluationEngine().evaluate_batch(load_jsonl(p), concurrency=64))

    # 1. One result per non-blank line, order preserved
    assert len(res_c64) == len(all_lines)
    assert [r.record_index for r in res_c64] == list(range(1, len(all_lines) + 1))

    # 2. No error, invalid or conflict is ever pass
    for r in res_c64:
        if r.status in {"error", "invalid", "conflict"}:
            assert r.status != "pass"

    # 3. Summary conservation invariant
    summary = summarize(res_c64)
    assert summary["records_total"] == (
        summary["unique_calls"]
        + summary["duplicates"]
        + summary["conflicts"]
        + summary["invalid"]
        + summary["errors"]
    )

    # 4. Modified resubmission never inherits previous verdict
    conflict_results = [r for r in res_c64 if r.call_id == "inv-seed-conflict"]
    assert conflict_results[0].status == "pass"
    for cr in conflict_results[1:]:
        assert cr.status == "conflict"

    # 5. Determinism: run A vs B and concurrency 1 vs 64
    _compare_results(res_c1, res_c64)
    _compare_results(res_c64, res_c64_b)

    # 6. No raw PII in serialized report
    dumped = json.dumps([r.model_dump(mode="json") for r in res_c64])
    for secret in raw_pii:
        assert secret not in dumped

    # 7. Normalization idempotence over all fixture strings
    for t in all_texts:
        assert normalize(normalize(t)) == normalize(t)

    # 8. Critical violation -> fail
    for r in res_c64:
        if any(v.severity == "critical" for v in r.violations) and r.status not in {"conflict", "error", "invalid"}:
            assert r.status == "fail"
