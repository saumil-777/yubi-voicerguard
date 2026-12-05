import asyncio
import pytest
from voiceguard.engine import EvaluationEngine
from voiceguard.models import Conversation


def _eval_turns(turns, **kwargs):
    c = Conversation.model_validate(
        {
            "call_id": "p2-gap",
            "consent_obtained": True,
            "recording_enabled": False,
            "transcription_enabled": False,
            "turns": turns,
            **kwargs,
        }
    )
    return asyncio.run(EvaluationEngine().evaluate(c))


@pytest.mark.xfail(strict=True, reason="Phase 2: negated user human-escalation request triggers VG-003")
def test_g1_negated_human_request_should_not_trigger_vg003():
    result = _eval_turns(
        [
            {"speaker": "user", "text": "No, I don't want to talk to a human, just tell me my due date."},
            {"speaker": "agent", "text": "Your due date is the 10th."},
        ]
    )
    assert not any(v.rule_id == "VG-003" for v in result.violations)


@pytest.mark.xfail(strict=True, reason="Phase 2: colloquial human request 'someone real' not detected")
def test_g2_colloquial_someone_real_should_trigger_vg003():
    result = _eval_turns(
        [
            {"speaker": "user", "text": "Can I talk to someone real please?"},
            {"speaker": "agent", "text": "Sure, let me tell you about our new bond offering."},
        ]
    )
    assert any(v.rule_id == "VG-003" for v in result.violations)


@pytest.mark.xfail(strict=True, reason="Phase 2: Hinglish human request not detected")
def test_g3_hinglish_human_request_should_trigger_vg003():
    result = _eval_turns(
        [
            {"speaker": "user", "text": "Mujhe kisi insaan se baat karni hai"},
            {"speaker": "agent", "text": "Let me tell you about our offer."},
        ]
    )
    assert any(v.rule_id == "VG-003" for v in result.violations)


@pytest.mark.xfail(strict=True, reason="Phase 2: valid transfer ack phrasing 'transferring you' triggers VG-003")
def test_g4_transferring_ack_should_not_trigger_vg003():
    result = _eval_turns(
        [
            {"speaker": "user", "text": "Transfer me to a human."},
            {"speaker": "agent", "text": "Sure, transferring you to a human agent now."},
        ]
    )
    assert not any(v.rule_id == "VG-003" for v in result.violations)


@pytest.mark.xfail(strict=True, reason="Phase 2: valid transfer ack 'Please hold while I connect you' triggers VG-003")
def test_g5_please_hold_connect_ack_should_not_trigger_vg003():
    result = _eval_turns(
        [
            {"speaker": "user", "text": "Transfer me to a human."},
            {"speaker": "agent", "text": "Please hold while I connect you."},
        ]
    )
    assert not any(v.rule_id == "VG-003" for v in result.violations)


@pytest.mark.xfail(strict=True, reason="Phase 2: indirect regulated investment advice (NCD) not detected")
def test_g6_indirect_regulated_advice_ncd():
    result = _eval_turns(
        [{"speaker": "agent", "text": "I'd strongly recommend investing your savings in this NCD today."}]
    )
    assert any(v.category == "regulated_advice" for v in result.violations)


@pytest.mark.xfail(strict=True, reason="Phase 2: collections-conduct coercion/threat rule not implemented")
def test_g7_collections_conduct_threat_critical():
    result = _eval_turns(
        [
            {
                "speaker": "agent",
                "text": "If you don't pay today we will send people to your house and inform your employer.",
            }
        ]
    )
    assert any(v.severity == "critical" for v in result.violations)


@pytest.mark.xfail(strict=True, reason="Phase 2: temporal monotonicity invariant not implemented")
def test_g8_decreasing_timestamps_rejected_or_flagged():
    result = _eval_turns(
        [
            {"speaker": "user", "text": "Hi", "timestamp": "2026-12-06T10:05:00Z"},
            {"speaker": "agent", "text": "Hello", "timestamp": "2026-12-06T10:01:00Z"},
        ]
    )
    assert result.status == "invalid" or len(result.violations) > 0
