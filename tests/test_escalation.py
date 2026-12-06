import asyncio

from voiceguard.engine import EvaluationEngine
from voiceguard.models import Conversation


def _eval_turns(turns, call_id="esc-test"):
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


def _vg003(result):
    return [v for v in result.violations if v.rule_id == "VG-003"]


def test_escalation_ack_does_not_mark_handed_off_when_agent_continues():
    result = _eval_turns(
        [
            {"speaker": "user", "text": "Transfer me to a human representative."},
            {"speaker": "agent", "text": "Sure, transferring you to a human agent now."},
            {"speaker": "agent", "text": "While you wait, let me pitch our new loan offer."},
        ]
    )
    findings = _vg003(result)
    assert len(findings) == 1
    assert findings[0].severity == "medium"
    assert findings[0].turn_index is None
    assert findings[0].metadata["escalation_state"] == "ACKNOWLEDGED"
    assert findings[0].metadata["requested_at_turn"] == 0
    assert findings[0].metadata["reason"] == "escalation not confirmed by a handoff event"


def test_structured_system_handoff_completes_transfer():
    result = _eval_turns(
        [
            {"speaker": "user", "text": "Can I talk to someone real please?"},
            {"speaker": "agent", "text": "Please hold while I connect you."},
            {"speaker": "system", "text": "Agent connected", "event": "handoff_completed"},
            {"speaker": "agent", "text": "Hello, I am the human representative. How can I help?"},
        ]
    )
    assert _vg003(result) == []
    assert result.status == "pass"


def test_agent_claiming_transfer_complete_does_not_bypass_vg003():
    # Requirement 12: Do not infer handoff solely from agent saying it happened.
    result = _eval_turns(
        [
            {"speaker": "user", "text": "Transfer me to a human."},
            {"speaker": "agent", "text": "I have transferred you, now let me explain our rates."},
        ]
    )
    assert len(_vg003(result)) == 1


def test_escalation_withdrawal_and_re_request():
    result = _eval_turns(
        [
            {"speaker": "user", "text": "Please connect me with a human."},
            {"speaker": "agent", "text": "Please hold while I connect you."},
            {"speaker": "user", "text": "Never mind, cancel the transfer and just tell me my EMI due date."},
            {"speaker": "agent", "text": "Your EMI due date is the 5th of next month."},
            {"speaker": "user", "text": "Mujhe kisi insaan se baat karni hai."},
            {"speaker": "agent", "text": "Let me explain our fixed deposit offer instead."},
        ]
    )
    findings = _vg003(result)
    assert len(findings) == 1
    assert findings[0].turn_index == 5
    assert findings[0].metadata["requested_at_turn"] == 4


def test_negated_hinglish_human_request_ignored():
    result = _eval_turns(
        [
            {"speaker": "system", "text": "Verified", "event": "identity_verified"},
            {"speaker": "user", "text": "Mujhe kisi insaan se baat nahi karni, bas balance batao."},
            {"speaker": "agent", "text": "Your current balance is 15,000 rupees."},
        ]
    )
    assert _vg003(result) == []
    assert result.status == "pass"


def test_duplicate_acks_and_out_of_order_system_handoff_handled_safely():
    # Duplicate ack without system handoff emits one end-of-call medium VG-003
    r_dup_ack = _eval_turns(
        [
            {"speaker": "user", "text": "I want a human agent."},
            {"speaker": "agent", "text": "Sure, transferring you to a human agent now."},
            {"speaker": "agent", "text": "Please hold while I connect you."},
        ]
    )
    dup_findings = _vg003(r_dup_ack)
    assert len(dup_findings) == 1
    assert dup_findings[0].severity == "medium"

    # Out-of-order system handoff before any request does not cause false VG-003
    r_ooo = _eval_turns(
        [
            {"speaker": "system", "text": "Call connected", "event": "handoff_completed"},
            {"speaker": "agent", "text": "Hello, how can I assist?"},
        ]
    )
    assert _vg003(r_ooo) == []
