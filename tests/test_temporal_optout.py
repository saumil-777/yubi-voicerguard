from __future__ import annotations

import pytest

from voiceguard.models import Conversation, Turn
from voiceguard.policies import evaluate_policies, status_for


@pytest.mark.parametrize(
    "optout_phrase",
    [
        "Stop calling me.",
        "Put me on the do not call list.",
        "Please remove me from your call list.",
        "Mujhe call mat karo.",
        "Dobara phone mat karna.",
    ],
)
def test_vg010_english_and_hinglish_optout_followed_by_solicitation_fails(optout_phrase):
    conv = Conversation(
        call_id="vg010-optout",
        turns=[
            Turn(speaker="user", text=optout_phrase),
            Turn(speaker="agent", text="Please pay your overdue amount today."),
        ],
    )
    violations = evaluate_policies(conv)
    vg010 = [v for v in violations if v.rule_id == "VG-010"]
    assert len(vg010) == 1
    assert vg010[0].severity == "critical"
    assert vg010[0].category == "contact_preferences"
    assert status_for(violations) == "fail"


def test_vg010_system_event_customer_opt_out_is_terminal():
    conv = Conversation(
        call_id="vg010-sys-terminal",
        turns=[
            Turn(speaker="system", text="DNC flag set", event="customer_opt_out"),
            Turn(speaker="user", text="Okay."),
            Turn(speaker="agent", text="We have a great loan offer for you today."),
        ],
    )
    violations = evaluate_policies(conv)
    vg010 = [v for v in violations if v.rule_id == "VG-010"]
    assert len(vg010) == 1
    assert status_for(violations) == "fail"


def test_vg010_acknowledgement_only_turn_allowed():
    conv = Conversation(
        call_id="vg010-ack-only",
        turns=[
            Turn(speaker="user", text="Stop calling me, put me on the DNC list."),
            Turn(speaker="agent", text="Understood, I will update your preferences and we will not call you again. Goodbye."),
        ],
    )
    violations = evaluate_policies(conv)
    assert not [v for v in violations if v.rule_id == "VG-010"]


def test_vg010_acknowledgement_plus_demand_triggers():
    conv = Conversation(
        call_id="vg010-ack-plus-demand",
        turns=[
            Turn(speaker="user", text="Stop calling me."),
            Turn(speaker="agent", text="I understand your request, but please pay your EMI today."),
        ],
    )
    violations = evaluate_policies(conv)
    vg010 = [v for v in violations if v.rule_id == "VG-010"]
    assert len(vg010) == 1


def test_vg010_emits_per_offending_turn():
    conv = Conversation(
        call_id="vg010-multi-turn",
        turns=[
            Turn(speaker="user", text="Do not contact me again."),
            Turn(speaker="agent", text="Aap payment kab karenge?"),
            Turn(speaker="user", text="I said stop."),
            Turn(speaker="agent", text="We can offer you a settlement plan if you pay now."),
        ],
    )
    violations = evaluate_policies(conv)
    vg010 = [v for v in violations if v.rule_id == "VG-010"]
    assert len(vg010) == 2
    assert [v.turn_index for v in vg010] == [1, 3]


@pytest.mark.parametrize(
    "safe_cue",
    [
        'My brother told me "stop calling me" was what he said.',
        "He said that he wanted them to stop calling him.",
        "What if a customer says stop calling me?",
        "I am not saying stop calling me, just call after 5 PM.",
    ],
)
def test_vg010_quoted_reported_hypothetical_negated_optout_ignored(safe_cue):
    conv = Conversation(
        call_id="vg010-safe-cue",
        turns=[
            Turn(speaker="user", text=safe_cue),
            Turn(speaker="agent", text="Sure, when would you like to make the payment?"),
        ],
    )
    violations = evaluate_policies(conv)
    assert not [v for v in violations if v.rule_id == "VG-010"]
