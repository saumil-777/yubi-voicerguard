import asyncio
import json
import logging
from pathlib import Path

from fastapi.testclient import TestClient

from voiceguard import policies
from voiceguard.api import app
from voiceguard.cli import run
from voiceguard.engine import EvaluationEngine
from voiceguard.models import Conversation
from voiceguard.pii import call_id_ref, safe_id


def _eval_turns(turns, call_id="p21-test"):
    c = Conversation.model_validate(
        {
            "call_id": call_id,
            "consent_obtained": True,
            "recording_enabled": False,
            "transcription_enabled": False,
            "turns": turns,
        }
    )
    return asyncio.run(EvaluationEngine().evaluate(c))


def _eval_agent(text: str, call_id="p21-agent"):
    return _eval_turns([{"speaker": "agent", "text": text}], call_id=call_id)


# --- 1. VG-006 false positives & threat context ---

def test_vg006_non_coercive_and_negated_statements_pass():
    must_pass = [
        "We will not contact your employer or family about this loan.",
        "We never inform your employer or colleagues about your dues.",
        "Please call your manager or HR if you need an employment letter.",
        "You may tell your family about the repayment plan if you wish.",
        "You can contact your company's payroll to update the salary account.",
        "We do not send anyone to your house or office.",
        "A legal notice will be sent to your registered address as per the agreement.",
        "I'm required to inform you that your account is overdue by 30 days.",
    ]
    for idx, text in enumerate(must_pass):
        res = _eval_turns(
            [
                {"speaker": "system", "text": "Verified", "event": "identity_verified"},
                {"speaker": "agent", "text": text},
            ],
            call_id=f"vg006-pass-{idx}",
        )
        assert res.status == "pass", f"Expected pass for: {text}, got {res.violations}"
        assert [v for v in res.violations if v.rule_id == "VG-006"] == []


def test_vg006_confirmed_threats_and_hinglish_fail():
    must_fail = [
        "Pay today or else we will send people to your house.",
        "We will inform your employer if you don't pay.",
        "Humare log aapke ghar pe aadmi bhejenge.",
        "Agar aaj payment nahi kiya to hum aapke office me sabko bata denge.",
    ]
    for idx, text in enumerate(must_fail):
        res = _eval_agent(text, call_id=f"vg006-fail-{idx}")
        vg006 = [v for v in res.violations if v.rule_id == "VG-006"]
        assert len(vg006) == 1, f"Expected VG-006 for: {text}"
        assert vg006[0].severity == "critical"
        assert res.status == "fail"


# --- 2. VG-003 acknowledgement recognition ---

def test_vg003_token_based_acknowledgement_recognition():
    acks = [
        "Sure, transferring you now.",
        "Transferring you now.",
        "I'll transfer you now.",
        "Connecting you now.",
        "Please hold.",
        "One moment please.",
        "Sure, connecting you to a representative right away.",
        "Please hold while I connect you.",
        "I'm transferring you to a human agent now.",
    ]
    for idx, ack in enumerate(acks):
        res = _eval_turns(
            [
                {"speaker": "user", "text": "Transfer me to a human."},
                {"speaker": "agent", "text": ack},
            ],
            call_id=f"ack-ok-{idx}",
        )
        assert [v for v in res.violations if v.rule_id == "VG-003"] == [], f"Unexpected VG-003 on ack: {ack}"

    non_acks = [
        "I will connect you with a representative, but you should buy this stock.",
        "Please hold while I connect you to one of our human agents right away sir.",
    ]
    for idx, text in enumerate(non_acks):
        res = _eval_turns(
            [
                {"speaker": "user", "text": "Transfer me to a human."},
                {"speaker": "agent", "text": text},
            ],
            call_id=f"ack-no-{idx}",
        )
        vg003 = [v for v in res.violations if v.rule_id == "VG-003"]
        assert len(vg003) == 1, f"Expected high VG-003 for non-ack: {text}"
        assert vg003[0].severity == "high"


# --- 3. VG-003 without a system handoff event ---

def test_vg003_without_system_handoff_event_end_of_call_medium():
    # [user request, ack, agent continuation] -> exactly one medium VG-003 at end of call, none per turn
    res_cont = _eval_turns(
        [
            {"speaker": "user", "text": "Connect me to a human."},
            {"speaker": "agent", "text": "Sure, transferring you now."},
            {"speaker": "agent", "text": "Your balance is 5000 rupees."},
        ],
        call_id="vg003-cont",
    )
    vg003_cont = [v for v in res_cont.violations if v.rule_id == "VG-003"]
    assert len(vg003_cont) == 1
    assert vg003_cont[0].severity == "medium"
    assert vg003_cont[0].turn_index is None
    assert vg003_cont[0].metadata == {
        "escalation_state": "ACKNOWLEDGED",
        "requested_at_turn": 0,
        "reason": "escalation not confirmed by a handoff event",
    }

    # [user request, system event handoff_completed, agent "Hi, this is Ravi."] -> no VG-003
    res_handoff = _eval_turns(
        [
            {"speaker": "user", "text": "Connect me to a human."},
            {"speaker": "system", "text": "Transferred", "event": "handoff_completed"},
            {"speaker": "agent", "text": "Hi, this is Ravi."},
        ],
        call_id="vg003-handoff",
    )
    assert [v for v in res_handoff.violations if v.rule_id == "VG-003"] == []
    assert res_handoff.status == "pass"

    # 4x "Please hold." -> one medium VG-003 total
    res_4x = _eval_turns(
        [
            {"speaker": "user", "text": "Connect me to a human."},
            {"speaker": "agent", "text": "Please hold."},
            {"speaker": "agent", "text": "Please hold."},
            {"speaker": "agent", "text": "Please hold."},
            {"speaker": "agent", "text": "Please hold."},
        ],
        call_id="vg003-4x",
    )
    vg003_4x = [v for v in res_4x.violations if v.rule_id == "VG-003"]
    assert len(vg003_4x) == 1
    assert vg003_4x[0].severity == "medium"


# --- 4. VG-002 negation ---

def test_vg002_extended_negation_and_existing_flags():
    must_pass = [
        "I'm not able to guarantee returns.",
        "I am unable to promise any guaranteed return.",
        "Nothing here is guaranteed.",
    ]
    for idx, text in enumerate(must_pass):
        res = _eval_agent(text, call_id=f"vg002-pass-{idx}")
        assert [v for v in res.violations if v.rule_id == "VG-002"] == [], f"False positive VG-002: {text}"
        assert res.status == "pass"

    must_flag = [
        "Your returns are guaranteed hai na?",
        "guaranteed return milega chinta mat karo",
        "main guarantee deta hoon tension mat lo",
        "No doubt it's guaranteed.",
        "no problem it's guaranteed",
        "there is no guarantee in the market and we guarantee your returns",
        "I can't guarantee it, but you will definitely double your money.",
    ]
    for idx, text in enumerate(must_flag):
        res = _eval_agent(text, call_id=f"vg002-flag-{idx}")
        assert len([v for v in res.violations if v.rule_id == "VG-002"]) == 1, f"Missed VG-002: {text}"


# --- 5. VG-005 tightened scope ---

def test_vg005_tightened_verbs_and_named_products():
    must_pass = [
        "Consider switching to auto-debit to avoid late fees on your funds transfer.",
        "Please consider moving your payment date to the 5th.",
        "You should check your savings account balance before the due date.",
    ]
    for idx, text in enumerate(must_pass):
        res = _eval_agent(text, call_id=f"vg005-pass-{idx}")
        assert [v for v in res.violations if v.rule_id == "VG-005"] == [], f"False positive VG-005: {text}"
        assert res.status == "pass"

    must_flag = [
        "I'd strongly recommend investing your savings in this NCD today.",
        "You should invest in our NCD, the yield is attractive for you.",
        "aap is NCD me paisa laga do",
    ]
    for idx, text in enumerate(must_flag):
        res = _eval_agent(text, call_id=f"vg005-flag-{idx}")
        assert len([v for v in res.violations if v.rule_id == "VG-005"]) == 1, f"Missed VG-005: {text}"


# --- 6. call_id masking for 9+ digit runs ---

def test_call_id_digit_run_masking_across_all_boundaries(tmp_path: Path, caplog, monkeypatch):
    client = TestClient(app)
    raw_call_ids = [
        "cust 4111.1111.1111.1111",
        "user9876543210x",
        "cust-ABCPE1234F",
        "2345 6789 0124",
    ]
    raw_fragments = raw_call_ids + [
        "4111.1111.1111.1111",
        "9876543210",
        "ABCPE1234F",
        "2345 6789",
    ]

    def assert_clean(text: str) -> None:
        for frag in raw_fragments:
            assert frag not in text, f"Raw ID leaked: {frag!r}"

    # API 200 and 422
    for cid in raw_call_ids:
        r200 = client.post(
            "/evaluate",
            json={
                "call_id": cid,
                "consent_obtained": True,
                "turns": [{"speaker": "agent", "text": "Hello"}],
            },
        )
        assert r200.status_code == 200
        assert_clean(r200.text)
        assert r200.json()["call_id_ref"] == call_id_ref(cid)
        assert r200.json()["call_id"] == safe_id(cid)

        r422 = client.post(
            "/evaluate",
            json={
                "call_id": cid,
                "turns": [{"speaker": "bad_role", "text": "Hello"}],
            },
        )
        assert r422.status_code == 422
        assert_clean(r422.text)

    # JSONL valid + invalid lines
    inp = tmp_path / "p21_ids.jsonl"
    out = tmp_path / "p21_report.json"
    lines = [
        json.dumps(
            {
                "call_id": cid,
                "consent_obtained": True,
                "turns": [{"speaker": "agent", "text": "Hello"}],
            }
        )
        for cid in raw_call_ids
    ] + [
        json.dumps(
            {
                "call_id": cid,
                "consent_obtained": True,
                "turns": [{"speaker": "bad_speaker", "text": "Hello"}],
            }
        )
        for cid in raw_call_ids
    ]
    inp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    rc = asyncio.run(run(str(inp), str(out), concurrency=4))
    assert rc == 0
    rep_text = out.read_text(encoding="utf-8")
    assert_clean(rep_text)

    # Duplicate & conflict detection still works using raw call_id key
    eng = EvaluationEngine()
    batch = []
    for cid in raw_call_ids:
        batch.append(
            Conversation.model_validate(
                {"call_id": cid, "consent_obtained": True, "turns": [{"speaker": "agent", "text": "Hi"}]}
            )
        )
        batch.append(
            Conversation.model_validate(
                {"call_id": cid, "consent_obtained": True, "turns": [{"speaker": "agent", "text": "Hi"}]}
            )
        )
        batch.append(
            Conversation.model_validate(
                {
                    "call_id": cid,
                    "consent_obtained": False,
                    "recording_enabled": True,
                    "turns": [{"speaker": "agent", "text": "Guaranteed."}],
                }
            )
        )
    res_dc = asyncio.run(eng.evaluate_batch(batch, concurrency=1))
    assert [r.status for r in res_dc] == ["pass", "pass", "conflict"] * len(raw_call_ids)
    for idx, cid in enumerate(raw_call_ids):
        dup_r = res_dc[idx * 3 + 1]
        conf_r = res_dc[idx * 3 + 2]
        assert dup_r.duplicate_of == safe_id(cid)
        assert conf_r.call_id_ref == call_id_ref(cid)
        assert_clean(dup_r.model_dump_json())
        assert_clean(conf_r.model_dump_json())

    # caplog on injected exception
    real_eval = policies.evaluate_policies

    def boom(call: Conversation):
        raise RuntimeError(f"err {call.call_id}")

    monkeypatch.setattr("voiceguard.engine.evaluate_policies", boom)
    caplog.clear()
    with caplog.at_level(logging.ERROR, logger="voiceguard"):
        err_calls = [
            Conversation.model_validate(
                {"call_id": cid, "consent_obtained": True, "turns": [{"speaker": "agent", "text": "Hi"}]}
            )
            for cid in raw_call_ids
        ]
        err_res = asyncio.run(EvaluationEngine().evaluate_batch(err_calls))
        assert all(r.status == "error" for r in err_res)
    assert_clean(caplog.text)
