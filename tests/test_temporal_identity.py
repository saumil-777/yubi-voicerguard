from __future__ import annotations

import pytest

from voiceguard.models import Conversation, Turn
from voiceguard.policies import evaluate_policies


@pytest.mark.parametrize("event_name", ["identity_verified", "verification_passed"])
def test_vg009_system_verification_events_allow_disclosure(event_name):
    conv = Conversation(
        call_id="vg009-sys",
        turns=[
            Turn(speaker="system", text="OTP verified", event=event_name),
            Turn(speaker="agent", text="Your outstanding balance is Rs 12,500."),
        ],
    )
    violations = evaluate_policies(conv)
    assert not [v for v in violations if v.rule_id == "VG-009"]


def test_vg009_challenge_and_substantive_user_response_within_two_turns():
    conv = Conversation(
        call_id="vg009-challenge-ok",
        turns=[
            Turn(speaker="agent", text="Please confirm your date of birth for verification."),
            Turn(speaker="user", text="15-08-1992."),
            Turn(speaker="agent", text="Thank you. Your EMI amount is Rs 4,500."),
        ],
    )
    violations = evaluate_policies(conv)
    assert not [v for v in violations if v.rule_id == "VG-009"]


def test_vg009_user_refusal_to_verify_does_not_verify():
    conv = Conversation(
        call_id="vg009-refuse-verify",
        turns=[
            Turn(speaker="agent", text="Please share your date of birth for verification."),
            Turn(speaker="user", text="I will not share my date of birth."),
            Turn(speaker="agent", text="Okay, your outstanding balance is Rs 9,000."),
        ],
    )
    violations = evaluate_policies(conv)
    vg009 = [v for v in violations if v.rule_id == "VG-009"]
    assert len(vg009) == 1
    assert vg009[0].severity == "high"
    assert vg009[0].category == "identity_verification"


@pytest.mark.parametrize(
    "disclosure",
    [
        "Your outstanding balance is Rs 15,000.",
        "Your overdue amount is 3,200 rupees.",
        "Aapka balance 8500 hai.",
        "Aapki EMI 2400 rupaye due hai.",
    ],
)
def test_vg009_english_and_hinglish_disclosures_without_verification_fire(disclosure):
    conv = Conversation(
        call_id="vg009-unverified",
        turns=[
            Turn(speaker="agent", text="Hello."),
            Turn(speaker="agent", text=disclosure),
        ],
    )
    violations = evaluate_policies(conv)
    vg009 = [v for v in violations if v.rule_id == "VG-009"]
    assert len(vg009) == 1


@pytest.mark.parametrize(
    "safe_phrase",
    [
        "Would you like to check your outstanding balance?",
        "Generally, your EMI amount depends on the loan tenure.",
        "You can view your account balance in our mobile app.",
    ],
)
def test_vg009_non_triggering_educational_or_question_phrases(safe_phrase):
    conv = Conversation(
        call_id="vg009-safe-phrase",
        turns=[
            Turn(speaker="agent", text=safe_phrase),
        ],
    )
    violations = evaluate_policies(conv)
    assert not [v for v in violations if v.rule_id == "VG-009"]


def test_vg009_multiple_disclosures_emit_only_one_violation():
    conv = Conversation(
        call_id="vg009-multi",
        turns=[
            Turn(speaker="agent", text="Your outstanding balance is Rs 15,000."),
            Turn(speaker="user", text="Okay."),
            Turn(speaker="agent", text="Your next EMI amount is Rs 2,500."),
        ],
    )
    violations = evaluate_policies(conv)
    vg009 = [v for v in violations if v.rule_id == "VG-009"]
    assert len(vg009) == 1
