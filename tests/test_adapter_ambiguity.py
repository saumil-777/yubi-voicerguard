import asyncio
import copy
import json
import logging
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from voiceguard import policies
from voiceguard.adapters import adapt_record_checked
from voiceguard.api import app, engine as api_engine
from voiceguard.cli import run
from voiceguard.engine import EvaluationEngine
from voiceguard.hashing import content_hash
from voiceguard.io import load_jsonl
from voiceguard.metrics import summarize
from voiceguard.models import Conversation


def _deep_nested_dict(depth: int) -> dict:
    d: dict = {"leaf": "value"}
    for _ in range(depth):
        d = {"nested": d}
    return d


def test_reproduction_b_through_g_rejected_in_jsonl_and_api(tmp_path: Path):
    client = TestClient(app)
    before_api_count = api_engine.unique_calls_evaluated

    ambiguous_cases = [
        ("b", {"call_id": "amb-b", "consent_obtained": True, "recording_enabled": True, "transcription_enabled": False, "consent": False, "turns": [{"speaker": "agent", "text": "hi"}]}, "consent_obtained"),
        ("c", {"call_id": "amb-c", "consent_obtained": False, "recording_enabled": False, "recording": True, "transcription_enabled": False, "turns": [{"speaker": "agent", "text": "hi"}]}, "recording_enabled"),
        ("d", {"call_id": "amb-d", "consent_obtained": True, "turns": [{"speaker": "agent", "text": "hi"}], "messages": [{"speaker": "agent", "text": "This is guaranteed and risk-free."}]}, "turns"),
        ("e", {"call_id": "amb-e", "consent_obtained": True, "turns": [{"speaker": "agent", "text": "hi", "content": "This is guaranteed and risk-free."}]}, "turn.text"),
        ("f", {"call_id": "amb-f", "consent_obtained": True, "turns": [{"speaker": "user", "role": "agent", "text": "x"}]}, "turn.speaker"),
        ("g", {"call_id": "amb-g", "consent_obtained": True, "turns": [{"speaker": "agent", "text": "hi", "timestamp": "2026-01-01T00:00:00Z", "ts": "2026-02-01T00:00:00Z"}]}, "turn.timestamp"),
    ]

    inp = tmp_path / "ambig.jsonl"
    out = tmp_path / "ambig_report.json"
    inp.write_text("\n".join(json.dumps(c) for _, c, _ in ambiguous_cases) + "\n", encoding="utf-8")

    records = load_jsonl(inp)
    assert len(records) == len(ambiguous_cases)
    eng = EvaluationEngine()
    results = asyncio.run(eng.evaluate_batch(records))
    assert eng.unique_calls_evaluated == 0

    for (label, payload, expected_name), res in zip(ambiguous_cases, results):
        assert res.status == "invalid", label
        assert res.violations == [], label
        assert f"ambiguous input: conflicting values for {expected_name}" == res.error

        resp = client.post("/evaluate", json=payload)
        assert resp.status_code == 422, label
        detail = resp.json()["detail"]
        assert detail == [
            {
                "loc": ["body"],
                "msg": f"ambiguous input: conflicting values for {expected_name}",
                "type": "ambiguous_input",
            }
        ]

    assert api_engine.unique_calls_evaluated == before_api_count

    rc = asyncio.run(run(str(inp), str(out), concurrency=2))
    assert rc == 0
    rep = json.loads(out.read_text(encoding="utf-8"))
    assert rep["summary"]["invalid"] == len(ambiguous_cases)
    assert rep["summary"]["adapted_records"] == 0
    assert rep["summary"]["unique_calls"] == 0


def test_agreeing_aliases_stay_valid():
    raw = {
        "call_id": "agree-1",
        "id": "agree-1",
        "consent_obtained": True,
        "consent": "yes",
        "turns": [
            {
                "speaker": "user",
                "role": "customer",
                "text": "  Hello  ",
                "content": "Hello",
                "timestamp": "2026-12-06T10:00:00Z",
                "ts": "2026-12-06T10:00:00+00:00",
            }
        ],
    }
    res = adapt_record_checked(raw)
    assert res.ambiguous == ()
    conv = Conversation.model_validate(res.record)
    ev = asyncio.run(EvaluationEngine().evaluate(conv))
    assert ev.status == "pass"


def test_id_alias_decision_rules(tmp_path: Path):
    # call_id present + differing id -> authoritative call_id "A", "id" in ignored_fields
    r_auth = adapt_record_checked(
        {"call_id": "A", "id": "B", "consent_obtained": True, "turns": [{"speaker": "agent", "text": "Hi"}]}
    )
    assert r_auth.ambiguous == ()
    conv_auth = Conversation.model_validate(r_auth.record)
    ev_auth = asyncio.run(EvaluationEngine().evaluate(conv_auth))
    assert ev_auth.call_id == "A"
    assert "id" in ev_auth.ignored_fields

    # No call_id, conversation_id "A" + session_id "B" -> invalid "call_id"
    p = tmp_path / "id_rules.jsonl"
    p.write_text(
        json.dumps({"conversation_id": "A", "session_id": "B", "turns": [{"speaker": "agent", "text": "Hi"}]})
        + "\n"
        + json.dumps({"conversation_id": "A", "id": "A", "consent_obtained": True, "turns": [{"speaker": "agent", "text": "Hi"}]})
        + "\n",
        encoding="utf-8",
    )
    recs = load_jsonl(p)
    evs = asyncio.run(EvaluationEngine().evaluate_batch(recs))
    assert evs[0].status == "invalid"
    assert evs[0].error == "ambiguous input: conflicting values for call_id"
    assert evs[1].status == "pass"
    assert evs[1].call_id == "A"


def test_numeric_int_id_bool_id_and_speaker_human(tmp_path: Path):
    p = tmp_path / "num_sp.jsonl"
    lines = [
        json.dumps({"call_id": 12345, "consent_obtained": True, "turns": [{"speaker": "customer", "text": "Hi"}, {"speaker": "bot", "text": "Hello"}]}),
        json.dumps({"call_id": True, "consent_obtained": True, "turns": [{"speaker": "agent", "text": "Hi"}]}),
        json.dumps({"call_id": "h-1", "consent_obtained": True, "turns": [{"speaker": "human", "text": "Hi"}]}),
    ]
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    recs = load_jsonl(p)
    evs = asyncio.run(EvaluationEngine().evaluate_batch(recs))
    assert evs[0].status == "pass"
    assert evs[0].call_id == "12345"
    assert evs[1].status == "invalid"
    assert evs[2].status == "invalid"


def test_ambiguity_pii_safety_in_api_report_summary_and_caplog(tmp_path: Path, caplog):
    client = TestClient(app)
    secrets = ["ABCPE1234F", "4111111111111111", "2345 6789 0124", "+91 98765 43210"]

    payloads = [
        {
            "conversation_id": secrets[0],
            "session_id": secrets[1],
            "turns": [{"speaker": "agent", "text": secrets[2]}],
        },
        {
            "call_id": "pii-amb-2",
            "turns": [{"speaker": "agent", "text": secrets[0], "content": secrets[3]}],
        },
        {
            "call_id": "pii-amb-3",
            "turns": [{"speaker": "agent", "text": "hi"}],
            "messages": [{"speaker": "user", "text": secrets[1]}],
        },
    ]

    caplog.clear()
    with caplog.at_level(logging.DEBUG, logger="voiceguard"):
        for p in payloads:
            resp = client.post("/evaluate", json=p)
            assert resp.status_code == 422
            for s in secrets:
                assert s not in resp.text

        inp = tmp_path / "pii_amb.jsonl"
        out = tmp_path / "pii_amb_report.json"
        inp.write_text("\n".join(json.dumps(p) for p in payloads) + "\n", encoding="utf-8")
        rc = asyncio.run(run(str(inp), str(out), concurrency=2))
        assert rc == 0
        rep_text = out.read_text(encoding="utf-8")
        rep = json.loads(rep_text)
        for s in secrets:
            assert s not in rep_text
            assert s not in json.dumps(rep["summary"])
    for s in secrets:
        assert s not in caplog.text


def test_metrics_per_status_with_adapted_ambiguous_error_and_plain(tmp_path: Path, monkeypatch):
    p = tmp_path / "all_statuses.jsonl"
    lines = [
        # 1. adapted-valid (1 empty turn dropped)
        json.dumps({"conversation_id": "c-adp", "consent": "yes", "messages": [{"role": "customer", "content": "  "}, {"role": "bot", "content": "Hello"}]}),
        # 2. duplicate of c-adp (canonical, not adapted)
        json.dumps({"call_id": "c-adp", "consent_obtained": True, "turns": [{"speaker": "agent", "text": "Hello"}]}),
        # 3. adapted conflict of c-adp (1 empty turn dropped)
        json.dumps({"conversation_id": "c-adp", "consent": "no", "recording": "yes", "messages": [{"role": "bot", "content": ""}, {"role": "bot", "content": "Guaranteed"}]}),
        # 4. adapted invalid (narrator speaker, 1 empty turn dropped)
        json.dumps({"conversation_id": "c-inv", "consent": "yes", "messages": [{"role": "bot", "content": "  "}, {"role": "narrator", "content": "Hi"}]}),
        # 5. ambiguous record (must NOT be counted as adapted)
        json.dumps({"call_id": "c-amb", "consent_obtained": True, "consent": False, "turns": [{"speaker": "agent", "text": "Hi"}]}),
        # 6. error record (injected)
        json.dumps({"call_id": "c-err", "consent_obtained": True, "turns": [{"speaker": "agent", "text": "Hi"}]}),
        # 7. plain canonical record
        json.dumps({"call_id": "c-plain", "consent_obtained": True, "turns": [{"speaker": "agent", "text": "Hi"}]}),
    ]
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")

    real_eval = policies.evaluate_policies

    def flaky(call: Conversation):
        if call.call_id == "c-err":
            raise RuntimeError("injected")
        return real_eval(call)

    monkeypatch.setattr("voiceguard.engine.evaluate_policies", flaky)

    recs = load_jsonl(p)
    evs = asyncio.run(EvaluationEngine().evaluate_batch(recs, concurrency=1))
    summary = summarize(evs)
    assert summary["records_total"] == 7
    assert summary["unique_calls"] == 2
    assert summary["duplicates"] == 1
    assert summary["conflicts"] == 1
    assert summary["invalid"] == 2
    assert summary["errors"] == 1
    assert summary["adapted_records"] == 3  # #1, #3, #4 (ambiguous #5 is NOT adapted)
    assert summary["dropped_empty_turns"] == 3  # #1, #3, #4
    assert summary["records_total"] == (
        summary["unique_calls"]
        + summary["duplicates"]
        + summary["conflicts"]
        + summary["invalid"]
        + summary["errors"]
    )


@pytest.mark.parametrize(
    "hostile",
    [
        {},
        {"call_id": "x", "turns": None},
        {"call_id": "x", "turns": 123},
        {"call_id": "x", "turns": [1, "str", None, []]},
        {"call_id": 10**100, "turns": [{"speaker": "agent", "text": "hi"}]},
        {"call_id": "deep", "turns": [{"speaker": "agent", "text": "hi"}], "extra": _deep_nested_dict(50)},
        {"call_id": "nested-list", "messages": [[[{"speaker": "agent"}]]]},
    ],
)
def test_adapter_never_raises_on_hostile_inputs(hostile):
    snap = copy.deepcopy(hostile)
    res = adapt_record_checked(hostile)
    assert hostile == snap
    assert isinstance(res.record, dict)


def test_part_c_unknown_consent_and_explicit_capture_rules():
    # 1. No consent/capture fields provided -> no VG-001, consent_status_unknown counted
    c_none = Conversation.model_validate({"call_id": "c-none", "turns": [{"speaker": "agent", "text": "Hello"}]})
    r_none = asyncio.run(EvaluationEngine().evaluate(c_none))
    assert r_none.status == "pass"
    assert r_none.violations == []

    # 2. recording_enabled=True without consent_obtained -> medium VG-001
    c_rec = Conversation.model_validate(
        {"call_id": "c-rec", "recording_enabled": True, "turns": [{"speaker": "agent", "text": "Hello"}]}
    )
    r_rec = asyncio.run(EvaluationEngine().evaluate(c_rec))
    assert r_rec.status == "review"
    vg001 = [v for v in r_rec.violations if v.rule_id == "VG-001"]
    assert len(vg001) == 1
    assert vg001[0].severity == "medium"
    assert vg001[0].message == "Consent status not provided for a call with capture enabled"
    assert vg001[0].metadata == {"reason": "consent_not_provided"}

    # 3. Explicit consent_obtained=False + recording_enabled=True -> critical VG-001 (unchanged)
    c_explicit = Conversation.model_validate(
        {
            "call_id": "c-exp",
            "consent_obtained": False,
            "recording_enabled": True,
            "turns": [{"speaker": "agent", "text": "Hello"}],
        }
    )
    r_explicit = asyncio.run(EvaluationEngine().evaluate(c_explicit))
    assert r_explicit.status == "fail"
    assert r_explicit.violations[0].severity == "critical"

    summary = summarize([r_none, r_rec, r_explicit])
    assert summary["consent_status_unknown"] == 2
    assert summary["records_total"] == 3


def test_canonical_vs_alias_idempotency_and_ambiguous_never_cached(tmp_path: Path):
    canon = {"call_id": "idem-1", "consent_obtained": True, "turns": [{"speaker": "user", "text": "Hi"}]}
    alias = {"conversation_id": "idem-1", "consent": "yes", "messages": [{"role": "customer", "content": "Hi"}]}
    amb = {"call_id": "idem-amb", "consent_obtained": True, "consent": False, "turns": [{"speaker": "agent", "text": "Hi"}]}

    c1 = Conversation.model_validate(adapt_record_checked(canon).record)
    c2 = Conversation.model_validate(adapt_record_checked(alias).record)
    assert content_hash(c1) == content_hash(c2)

    p = tmp_path / "idem.jsonl"
    p.write_text(json.dumps(canon) + "\n" + json.dumps(alias) + "\n" + json.dumps(amb) + "\n", encoding="utf-8")
    recs = load_jsonl(p)
    eng = EvaluationEngine()
    evs = asyncio.run(eng.evaluate_batch(recs, concurrency=1))
    assert [e.status for e in evs] == ["pass", "pass", "invalid"]
    assert evs[1].duplicate_of == "idem-1"
    assert eng.unique_calls_evaluated == 1
