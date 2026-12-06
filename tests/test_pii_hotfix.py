import asyncio
import hashlib
import json
import logging
from pathlib import Path

from fastapi.testclient import TestClient

from voiceguard.api import app
from voiceguard.cli import run
from voiceguard.engine import EvaluationEngine
from voiceguard.io import _recover_call_id, load_jsonl
from voiceguard.metrics import summarize
from voiceguard.models import Conversation
from voiceguard.pii import call_id_ref, is_valid_luhn, safe_field_name, safe_id
from voiceguard import policies

PII_FIXTURES = [
    "ABCPE1234F",
    "4111111111111111",
    "2345 6789 0124",
    "+91 98765 43210",
]

PII_CALL_IDS = [
    "cust-ABCPE1234F",
    "acct4111111111111111",
    "2345 6789 0124",
    "+91 98765 43210",
]


def _assert_no_raw_pii(text: str, extra_forbidden: list[str] | None = None) -> None:
    forbidden = list(PII_FIXTURES) + list(extra_forbidden or []) + ["98765 43210"]
    for secret in forbidden:
        assert secret not in text, f"Raw PII leaked: {secret!r}"


def test_safe_field_name_and_safe_id_helpers():
    assert safe_field_name("extra_top") == "extra_top"
    assert safe_field_name("ABCPE1234F") == "******234F"
    assert safe_field_name("4111111111111111") == "<field>"
    assert safe_field_name("2345 6789 0124") == "<field>"
    assert safe_field_name("+91 98765 43210") == "<field>"
    assert safe_field_name("a" * 42) == "<field>"

    assert safe_id("cust-ABCPE1234F") == "cust-******234F"
    assert safe_id("acct4111111111111111") == "acct************1111"
    assert safe_id("2345 6789 0124") == "**** **** 0124"
    assert safe_id("+91 98765 43210") == "*** ***** *3210"
    assert call_id_ref("cust-ABCPE1234F") == hashlib.sha256(b"cust-ABCPE1234F").hexdigest()[:12]


def test_ignored_fields_pii_not_leaked_in_api_model_or_report(tmp_path: Path):
    client = TestClient(app)

    # (a) unknown top-level field names, (b) unknown turn-level field names, (c) nested in value of unknown field
    payloads = [
        {
            "call_id": "ign-top",
            "consent_obtained": True,
            "turns": [{"speaker": "agent", "text": "Hello"}],
            **{secret: "v" for secret in PII_FIXTURES},
        },
        {
            "call_id": "ign-turn",
            "consent_obtained": True,
            "turns": [{"speaker": "agent", "text": "Hello", **{secret: "v" for secret in PII_FIXTURES}}],
        },
        {
            "call_id": "ign-nested",
            "consent_obtained": True,
            "unknown_bag": {
                "ABCPE1234F": "4111111111111111",
                "nested": {"2345 6789 0124": "+91 98765 43210"},
            },
            "turns": [
                {
                    "speaker": "agent",
                    "text": "Hello",
                    "turn_bag": {"ABCPE1234F": "+91 98765 43210"},
                }
            ],
        },
    ]

    for idx, payload in enumerate(payloads):
        # Model + Engine
        conv = Conversation.model_validate(payload)
        res = asyncio.run(EvaluationEngine().evaluate(conv))
        _assert_no_raw_pii(res.model_dump_json())
        assert res.ignored_fields_count >= 1

        # API 200
        resp = client.post("/evaluate", json=payload)
        assert resp.status_code == 200
        _assert_no_raw_pii(resp.text)

    # Written JSONL report
    inp = tmp_path / "ign.jsonl"
    out = tmp_path / "ign_report.json"
    inp.write_text("\n".join(json.dumps(p) for p in payloads) + "\n", encoding="utf-8")
    rc = asyncio.run(run(str(inp), str(out), concurrency=2))
    assert rc == 0
    _assert_no_raw_pii(out.read_text(encoding="utf-8"))


def test_ignored_fields_capped_at_20_with_true_count():
    extras = {f"extra_field_{i:02d}": i for i in range(25)}
    conv = Conversation.model_validate(
        {
            "call_id": "cap-25",
            "consent_obtained": True,
            "turns": [{"speaker": "agent", "text": "Hello"}],
            **extras,
        }
    )
    res = asyncio.run(EvaluationEngine().evaluate(conv))
    assert len(res.ignored_fields) == 20
    assert res.ignored_fields_count == 25

    # 25 distinct invalid-identifier field names all collapse to "<field>" yet count stays 25
    raw_numeric = {f"41110000000000{i:02d}": i for i in range(25)}
    conv_num = Conversation.model_validate(
        {
            "call_id": "cap-num-25",
            "consent_obtained": True,
            "turns": [{"speaker": "agent", "text": "Hello"}],
            **raw_numeric,
        }
    )
    res_num = asyncio.run(EvaluationEngine().evaluate(conv_num))
    assert res_num.ignored_fields == ["<field>"]
    assert res_num.ignored_fields_count == 25
    _assert_no_raw_pii(res_num.model_dump_json())


def test_call_id_pii_redacted_across_jsonl_api_summary_and_logs(tmp_path: Path, caplog, monkeypatch):
    client = TestClient(app)

    # (a) Valid JSONL + (b) Invalid JSONL (bad speaker)
    inp = tmp_path / "cid.jsonl"
    out = tmp_path / "cid_report.json"
    lines = [
        json.dumps(
            {
                "call_id": cid,
                "consent_obtained": True,
                "turns": [{"speaker": "agent", "text": "Hello"}],
            }
        )
        for cid in PII_CALL_IDS
    ] + [
        json.dumps(
            {
                "call_id": cid,
                "consent_obtained": True,
                "turns": [{"speaker": "invalid_role", "text": "Hello"}],
            }
        )
        for cid in PII_CALL_IDS
    ]
    inp.write_text("\n".join(lines) + "\n", encoding="utf-8")

    # _recover_call_id redacts directly
    for cid in PII_CALL_IDS:
        recovered = _recover_call_id({"call_id": cid})
        assert recovered is not None
        _assert_no_raw_pii(recovered, extra_forbidden=PII_CALL_IDS)

    rc = asyncio.run(run(str(inp), str(out), concurrency=4))
    assert rc == 0
    report_text = out.read_text(encoding="utf-8")
    _assert_no_raw_pii(report_text, extra_forbidden=PII_CALL_IDS)
    report = json.loads(report_text)
    for r, cid in zip(report["results"][:4], PII_CALL_IDS):
        assert r["status"] == "pass"
        assert r["call_id"] == safe_id(cid)
        assert r["call_id_ref"] == call_id_ref(cid)
    for r, cid in zip(report["results"][4:], PII_CALL_IDS):
        assert r["status"] == "invalid"
        assert r["call_id"] == safe_id(cid)
        assert r["call_id_ref"] == call_id_ref(cid)

    # (c) API 200 and 422
    for cid in PII_CALL_IDS:
        r200 = client.post(
            "/evaluate",
            json={
                "call_id": cid,
                "consent_obtained": True,
                "turns": [{"speaker": "agent", "text": "Hello"}],
            },
        )
        assert r200.status_code == 200
        _assert_no_raw_pii(r200.text, extra_forbidden=PII_CALL_IDS)
        assert r200.json()["call_id_ref"] == call_id_ref(cid)

        r422 = client.post(
            "/evaluate",
            json={
                "call_id": cid,
                "turns": [{"speaker": "bad_speaker", "text": "Hello"}],
            },
        )
        assert r422.status_code == 422
        _assert_no_raw_pii(r422.text, extra_forbidden=PII_CALL_IDS)

    # (d) Duplicate and conflict paths with PII call_ids + distinct IDs sharing mask
    card_a = "4111111111111111"
    card_b = "4161511111111111"
    assert is_valid_luhn(card_a) and is_valid_luhn(card_b)
    assert safe_id(card_a) == safe_id(card_b) == "************1111"
    assert call_id_ref(card_a) != call_id_ref(card_b)

    eng = EvaluationEngine()
    c_a1 = Conversation.model_validate(
        {"call_id": card_a, "consent_obtained": True, "turns": [{"speaker": "agent", "text": "Hi"}]}
    )
    c_a_dup = Conversation.model_validate(
        {"call_id": card_a, "consent_obtained": True, "turns": [{"speaker": "agent", "text": "Hi"}]}
    )
    c_a_conf = Conversation.model_validate(
        {"call_id": card_a, "consent_obtained": False, "recording_enabled": True, "turns": [{"speaker": "agent", "text": "Guaranteed"}]}
    )
    c_b = Conversation.model_validate(
        {"call_id": card_b, "consent_obtained": True, "turns": [{"speaker": "agent", "text": "Hi"}]}
    )
    c_b_conf = Conversation.model_validate(
        {"call_id": card_b, "consent_obtained": False, "recording_enabled": True, "turns": [{"speaker": "agent", "text": "Hi"}]}
    )
    res_dc = asyncio.run(eng.evaluate_batch([c_a1, c_a_dup, c_a_conf, c_b, c_b_conf], concurrency=1))
    assert [r.status for r in res_dc] == ["pass", "pass", "conflict", "pass", "conflict"]
    assert res_dc[1].duplicate_of == "************1111"
    assert res_dc[0].call_id_ref != res_dc[3].call_id_ref

    summary = summarize(res_dc)
    assert summary["unique_calls"] == 2
    assert summary["duplicates"] == 1
    assert summary["conflicts"] == 2
    assert summary["conflict_call_ids"] == ["************1111", "************1111"]
    _assert_no_raw_pii(json.dumps(summary), extra_forbidden=[card_a, card_b])

    # (e) caplog on injected rule exception must contain no raw call_id
    real_eval = policies.evaluate_policies

    def boom(call: Conversation):
        if call.call_id in PII_CALL_IDS:
            raise RuntimeError(f"boom for {call.call_id}")
        return real_eval(call)

    monkeypatch.setattr("voiceguard.engine.evaluate_policies", boom)
    caplog.clear()
    with caplog.at_level(logging.ERROR, logger="voiceguard"):
        err_calls = [
            Conversation.model_validate(
                {"call_id": cid, "consent_obtained": True, "turns": [{"speaker": "agent", "text": "Hi"}]}
            )
            for cid in PII_CALL_IDS
        ]
        err_res = asyncio.run(EvaluationEngine().evaluate_batch(err_calls))
        assert all(r.status == "error" for r in err_res)
        for r in err_res:
            _assert_no_raw_pii(r.model_dump_json(), extra_forbidden=PII_CALL_IDS)
    _assert_no_raw_pii(caplog.text, extra_forbidden=PII_CALL_IDS)
