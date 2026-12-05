import asyncio
import json
from voiceguard.engine import EvaluationEngine
from voiceguard.models import Conversation


def _agent_call(text: str, call_id: str = "pii-test") -> Conversation:
    return Conversation.model_validate(
        {
            "call_id": call_id,
            "consent_obtained": True,
            "recording_enabled": False,
            "transcription_enabled": False,
            "turns": [{"speaker": "agent", "text": text}],
        }
    )


def _vg004(result):
    return [v for v in result.violations if v.rule_id == "VG-004"]


def test_p1_card_luhn_valid_detected_and_masked():
    raw = "4111111111111111"
    result = asyncio.run(EvaluationEngine().evaluate(_agent_call(f"Your card {raw} is on file.")))
    v = _vg004(result)
    assert len(v) == 1
    assert result.status == "review"
    assert v[0].evidence == "************1111"
    assert raw not in json.dumps(result.model_dump(mode="json"))


def test_p2_aadhaar_verhoeff_valid_detected_and_masked():
    raw = "2345 6789 0124"
    result = asyncio.run(EvaluationEngine().evaluate(_agent_call(f"Your Aadhaar is {raw}.")))
    v = _vg004(result)
    assert len(v) == 1
    assert raw not in json.dumps(result.model_dump(mode="json"))
    assert "0124" in (v[0].evidence or "")
    assert "2345" not in (v[0].evidence or "")


def test_p3_aadhaar_bad_checksum_not_flagged():
    result = asyncio.run(EvaluationEngine().evaluate(_agent_call("Your Aadhaar is 2345 6789 0125.")))
    assert _vg004(result) == []


def test_p4_ticket_number_luhn_invalid_not_flagged():
    result = asyncio.run(EvaluationEngine().evaluate(_agent_call("Your ticket number is 2026120600123.")))
    assert _vg004(result) == []


def test_p5_amount_and_date_not_flagged():
    result = asyncio.run(
        EvaluationEngine().evaluate(_agent_call("Your outstanding amount is 1,250,000 rupees, due 12 05 2026 at 10 30."))
    )
    assert _vg004(result) == []


def test_p6_indian_mobile_detected_and_masked():
    raw = "+91 98765 43210"
    result = asyncio.run(EvaluationEngine().evaluate(_agent_call(f"Call us back on {raw}.")))
    v = _vg004(result)
    assert len(v) == 1
    dumped = json.dumps(result.model_dump(mode="json"))
    assert "98765 43210" not in dumped
    assert "98765" not in (v[0].evidence or "")
    assert "3210" in (v[0].evidence or "")


def test_p7_pan_detected_and_masked():
    raw = "ABCPE1234F"
    result = asyncio.run(EvaluationEngine().evaluate(_agent_call(f"Your PAN is {raw}.")))
    v = _vg004(result)
    assert len(v) == 1
    assert raw not in json.dumps(result.model_dump(mode="json"))
    assert "234F" in (v[0].evidence or "")


def test_evidence_from_other_rules_is_also_masked():
    raw_card = "4111111111111111"
    raw_pan = "ABCPE1234F"
    c = Conversation.model_validate(
        {
            "call_id": "vg003-pii",
            "consent_obtained": True,
            "recording_enabled": False,
            "transcription_enabled": False,
            "turns": [
                {"speaker": "user", "text": "Transfer me to a human representative."},
                {
                    "speaker": "agent",
                    "text": f"Your card {raw_card} and PAN {raw_pan} are guaranteed safe.",
                },
            ],
        }
    )
    result = asyncio.run(EvaluationEngine().evaluate(c))
    dumped = json.dumps(result.model_dump(mode="json"))
    assert raw_card not in dumped
    assert raw_pan not in dumped
    assert any(v.rule_id == "VG-003" for v in result.violations)


def test_user_spoken_pii_not_vg004():
    c = Conversation.model_validate(
        {
            "call_id": "user-pii",
            "consent_obtained": True,
            "recording_enabled": False,
            "transcription_enabled": False,
            "turns": [
                {"speaker": "user", "text": "My PAN is ABCPE1234F."},
                {"speaker": "agent", "text": "Thank you, I have noted that."},
            ],
        }
    )
    result = asyncio.run(EvaluationEngine().evaluate(c))
    assert _vg004(result) == []


def test_multiple_distinct_pii_in_single_agent_turn():
    pan = "ABCPE1234F"
    aadhaar = "2345 6789 0124"
    mobile = "+91 98765 43210"
    card = "4111111111111111"
    c = _agent_call(
        f"Your card {card}, Aadhaar {aadhaar}, PAN {pan}, and mobile {mobile} are on file.",
        call_id="multi-pii",
    )
    result = asyncio.run(EvaluationEngine().evaluate(c))
    findings = _vg004(result)
    assert len(findings) == 4
    assert result.status == "review"
    dumped = json.dumps(result.model_dump(mode="json"))
    for raw in (pan, aadhaar, mobile, card, "98765", "2345"):
        assert raw not in dumped
    evidences = [f.evidence for f in findings]
    assert "************1111" in evidences
    assert "**** **** 0124" in evidences
    assert "******234F" in evidences
    assert any(e and e.endswith("3210") and "*" in e for e in evidences)
