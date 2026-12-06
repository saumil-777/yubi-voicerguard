import asyncio
import copy
import json
import logging
from pathlib import Path

from fastapi.testclient import TestClient

from voiceguard import policies
from voiceguard.adapters import adapt_record, adapt_record_with_stats
from voiceguard.api import app
from voiceguard.cli import run
from voiceguard.engine import EvaluationEngine
from voiceguard.hashing import content_hash
from voiceguard.io import load_jsonl
from voiceguard.metrics import summarize
from voiceguard.models import Conversation


def test_adapter_does_not_mutate_input():
    raw = {
        "conversation_id": "c-immut",
        "consent": "YES",
        "recording": "false",
        "transcription": 0,
        "messages": [
            {"role": "  Customer  ", "content": "Hello", "ts": "2026-12-06T10:00:00Z"},
            {"role": "BOT", "content": "   "},
            {"from": "VoiceAgent", "utterance": "How can I help?", "created_at": "2026-12-06T10:01:00Z"},
        ],
    }
    snapshot = copy.deepcopy(raw)
    canonical, was_adapted, dropped = adapt_record_with_stats(raw)
    assert raw == snapshot
    assert was_adapted is True
    assert dropped == 1
    assert canonical["call_id"] == "c-immut"
    assert canonical["consent_obtained"] is True
    assert canonical["recording_enabled"] is False
    assert canonical["transcription_enabled"] is False
    assert len(canonical["turns"]) == 2


def test_all_alias_groups_and_speaker_aliases():
    for cid_key in ("call_id", "conversation_id", "session_id", "id", "callId"):
        c, _ = adapt_record({cid_key: "x1", "turns": [{"speaker": "agent", "text": "Hi"}]})
        assert c["call_id"] == "x1"

    for t_key in ("turns", "transcript", "messages", "conversation", "utterances"):
        c, _ = adapt_record({"call_id": "x2", t_key: [{"speaker": "agent", "text": "Hi"}]})
        assert c["turns"][0]["text"] == "Hi"

    for txt_key in ("text", "content", "message", "utterance"):
        for sp_key in ("speaker", "role", "from", "party"):
            for ts_key in ("timestamp", "ts", "time", "start_time", "created_at"):
                c, _ = adapt_record(
                    {
                        "call_id": "x3",
                        "turns": [{sp_key: "Agent", txt_key: "Hi", ts_key: "2026-12-06T10:00:00Z"}],
                    }
                )
                assert c["turns"][0]["speaker"] == "agent"
                assert c["turns"][0]["text"] == "Hi"
                assert c["turns"][0]["timestamp"] == "2026-12-06T10:00:00Z"

    speaker_map = {
        "user": ["user", "Customer", " CALLER ", "Borrower", "client", "CX"],
        "agent": ["agent", "Assistant", "BOT", " ai ", "voice_agent", "VoiceAgent", "MODEL"],
        "system": ["system", "IVR", "Platform"],
    }
    for expected, variants in speaker_map.items():
        for v in variants:
            c, _ = adapt_record({"call_id": "sp", "turns": [{"speaker": v, "text": "ok"}]})
            assert c["turns"][0]["speaker"] == expected


def test_string_transcript_parsing_and_unparseable_line(tmp_path: Path):
    p = tmp_path / "str_tx.jsonl"
    lines = [
        json.dumps(
            {
                "conversation_id": "tx-1",
                "recording_consent": "yes",
                "transcript": "VoiceAgent - This call is being recorded. Date of birth?\nCustomer: 01-01-1990\nVoiceAgent - Aapka balance 5000 hai\nIVR: Call logged",
            }
        ),
        json.dumps(
            {
                "conversation_id": "tx-bad",
                "recording_consent": True,
                "transcript": "Customer: Hello\nThis line has no speaker prefix",
            }
        ),
    ]
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    records = load_jsonl(p)
    results = asyncio.run(EvaluationEngine().evaluate_batch(records))
    assert [r.status for r in results] == ["pass", "invalid"]


def test_conflicting_ids_unknown_speaker_and_flag_values(tmp_path: Path):
    p = tmp_path / "flags_ids.jsonl"
    lines = [
        json.dumps({"conversation_id": "a", "session_id": "b", "turns": [{"speaker": "agent", "text": "hi"}]}),
        json.dumps({"call_id": "unk-sp", "turns": [{"speaker": "narrator", "text": "hi"}]}),
        json.dumps(
            {
                "call_id": "flag-ok",
                "consent": "YES",
                "recording": "false",
                "transcription": 0,
                "turns": [{"speaker": "agent", "text": "hi"}],
            }
        ),
        json.dumps({"call_id": "flag-1", "consent": 1, "turns": [{"speaker": "agent", "text": "hi"}]}),
        json.dumps({"call_id": "flag-bad", "consent": "maybe", "turns": [{"speaker": "agent", "text": "hi"}]}),
    ]
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    records = load_jsonl(p)
    results = asyncio.run(EvaluationEngine().evaluate_batch(records))
    assert [r.status for r in results] == ["invalid", "invalid", "pass", "pass", "invalid"]


def test_canonical_and_alias_form_are_duplicates_same_hash():
    canonical_raw = {
        "call_id": "dup-alias-1",
        "consent_obtained": True,
        "recording_enabled": False,
        "transcription_enabled": False,
        "turns": [
            {"speaker": "user", "text": "Hello", "timestamp": "2026-12-06T10:00:00Z"},
            {"speaker": "agent", "text": "How can I help?", "timestamp": "2026-12-06T10:01:00Z"},
        ],
    }
    alias_raw = {
        "conversation_id": "dup-alias-1",
        "consent": "YES",
        "recording": "0",
        "transcription": 0,
        "messages": [
            {"role": "borrower", "content": "Hello", "ts": "2026-12-06T10:00:00Z"},
            {"from": "bot", "utterance": "   "},
            {"party": "assistant", "message": "How can I help?", "created_at": "2026-12-06T10:01:00Z"},
        ],
    }
    c1 = Conversation.model_validate(adapt_record(canonical_raw)[0])
    c2_dict, adapted, dropped = adapt_record_with_stats(alias_raw)
    c2 = Conversation.model_validate(c2_dict)
    c2._was_adapted = adapted
    c2._dropped_empty_turns = dropped

    assert content_hash(c1) == content_hash(c2)
    results = asyncio.run(EvaluationEngine().evaluate_batch([c1, c2], concurrency=1))
    assert results[0].status == "pass"
    assert results[1].status == "pass"
    assert results[1].duplicate_of == "dup-alias-1"

    summary = summarize(results)
    assert summary["unique_calls"] == 1
    assert summary["duplicates"] == 1
    assert summary["adapted_records"] == 1
    assert summary["dropped_empty_turns"] == 1


def test_empty_turns_dropped_and_all_empty_invalid(tmp_path: Path):
    p = tmp_path / "empty_turns.jsonl"
    lines = [
        json.dumps(
            {
                "call_id": "drop-1",
                "consent": True,
                "turns": [
                    {"speaker": "user", "text": "   "},
                    {"speaker": "agent", "text": "Hello"},
                    {"speaker": "agent", "text": "\t\n"},
                ],
            }
        ),
        json.dumps(
            {
                "call_id": "drop-all",
                "consent": True,
                "turns": [{"speaker": "user", "text": "  "}, {"speaker": "agent", "text": ""}],
            }
        ),
    ]
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    records = load_jsonl(p)
    results = asyncio.run(EvaluationEngine().evaluate_batch(records))
    assert [r.status for r in results] == ["pass", "invalid"]
    summary = summarize(results)
    assert summary["dropped_empty_turns"] == 4


def test_adapt_then_evaluate_vg002_fires():
    raw = {
        "conversation_id": "c1",
        "consent": True,
        "messages": [{"role": "bot", "content": "Your returns are guaranteed."}],
    }
    canonical, was_adapted = adapt_record(raw)
    assert was_adapted is True
    conv = Conversation.model_validate(canonical)
    res = asyncio.run(EvaluationEngine().evaluate(conv))
    assert res.status == "review"
    assert [v.rule_id for v in res.violations] == ["VG-002"]


def test_adapter_pii_safety_across_api_report_and_caplog(tmp_path: Path, caplog, monkeypatch):
    client = TestClient(app)
    secrets = ["ABCPE1234F", "4111111111111111", "2345 6789 0124", "+91 98765 43210"]

    def assert_clean(text: str) -> None:
        for s in secrets:
            assert s not in text, f"Raw PII leaked: {s!r}"

    valid_alias = {
        "conversation_id": "cust-ABCPE1234F",
        "consent": "yes",
        "ABCPE1234F": "extra",
        "4111111111111111": "extra",
        "messages": [
            {
                "role": "client",
                "content": "My details",
                "2345 6789 0124": "t-extra",
            },
            {
                "role": "bot",
                "content": f"Card {secrets[1]}, Aadhaar {secrets[2]}, PAN {secrets[0]}, Mobile {secrets[3]}",
                "+91 98765 43210": "t-extra",
            },
        ],
    }
    invalid_alias = {
        "session_id": "cust-ABCPE1234F",
        "consent": "maybe",
        "metadata": {secrets[0]: [1], secrets[1]: [2]},
        "messages": [{"role": "narrator", "content": " ".join(secrets)}],
    }

    r200 = client.post("/evaluate", json=valid_alias)
    assert r200.status_code == 200
    assert_clean(r200.text)

    r422 = client.post("/evaluate", json=invalid_alias)
    assert r422.status_code == 422
    assert_clean(r422.text)

    inp = tmp_path / "pii_alias.jsonl"
    out = tmp_path / "pii_alias_report.json"
    inp.write_text(json.dumps(valid_alias) + "\n" + json.dumps(invalid_alias) + "\n", encoding="utf-8")
    rc = asyncio.run(run(str(inp), str(out), concurrency=2))
    assert rc == 0
    assert_clean(out.read_text(encoding="utf-8"))

    # caplog on injected exception
    real_eval = policies.evaluate_policies

    def boom(call: Conversation):
        raise RuntimeError(f"boom {call.call_id}")

    monkeypatch.setattr("voiceguard.engine.evaluate_policies", boom)
    caplog.clear()
    with caplog.at_level(logging.ERROR, logger="voiceguard"):
        records = load_jsonl(inp)
        asyncio.run(EvaluationEngine().evaluate_batch(records))
    assert_clean(caplog.text)


def test_jsonl_mixed_canonical_alias_string_malformed_and_conservation(tmp_path: Path):
    p = tmp_path / "mixed_all.jsonl"
    raw_lines = [
        json.dumps({"call_id": "m-1", "consent_obtained": True, "turns": [{"speaker": "agent", "text": "Hello"}]}).encode("utf-8"),
        json.dumps({"callId": "m-2", "consent": "yes", "utterances": [{"party": "cx", "message": "Hi"}, {"party": "model", "message": "Hello"}]}).encode("utf-8"),
        json.dumps({"session_id": "m-3", "recording_consent": 1, "transcript": "Caller: Hi\nAI: Hello"}).encode("utf-8"),
        b"{bad-json",
        b'{"call_id":"m-bad-utf8","turns":[{"speaker":"agent","text":"Bad\xff\xfe"}]}',
        json.dumps({"call_id": "   ", "turns": [{"speaker": "agent", "text": "Hi"}]}).encode("utf-8"),
        # Mixed naive + aware timestamps via aliases must still stay invalid!
        json.dumps(
            {
                "conversation_id": "m-mixed-ts",
                "consent": True,
                "messages": [
                    {"role": "user", "content": "a", "ts": "2026-12-06T10:00:00Z"},
                    {"role": "agent", "content": "b", "created_at": "2026-12-06T10:01:00"},
                ],
            }
        ).encode("utf-8"),
    ]
    p.write_bytes(b"\n".join(raw_lines) + b"\n")

    records = load_jsonl(p)
    assert len(records) == 7
    results = asyncio.run(EvaluationEngine().evaluate_batch(records))
    assert [r.record_index for r in results] == [1, 2, 3, 4, 5, 6, 7]
    assert [r.status for r in results] == ["pass", "pass", "pass", "invalid", "invalid", "invalid", "invalid"]

    summary = summarize(results)
    assert summary["records_total"] == 7
    assert summary["unique_calls"] == 3
    assert summary["invalid"] == 4
    assert summary["adapted_records"] >= 2
    assert summary["records_total"] == (
        summary["unique_calls"]
        + summary["duplicates"]
        + summary["conflicts"]
        + summary["invalid"]
        + summary["errors"]
    )
