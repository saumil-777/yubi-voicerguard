from __future__ import annotations

import pytest

from voiceguard.models import Conversation, Turn
from voiceguard.policies import evaluate_policies
from voiceguard.temporal import DEFAULT_CONFIG, TemporalConfig


@pytest.mark.parametrize(
    "bad_val",
    [True, False, 1.5, "2", 0, -1],
)
def test_temporal_config_rejects_invalid_values(bad_val):
    with pytest.raises(ValueError):
        TemporalConfig(recording_disclosure_window_agent_turns=bad_val)
    with pytest.raises(ValueError):
        TemporalConfig(escalation_response_window_agent_turns=bad_val)


def test_default_config_values():
    assert DEFAULT_CONFIG.recording_disclosure_window_agent_turns == 2
    assert DEFAULT_CONFIG.escalation_response_window_agent_turns == 1


@pytest.mark.parametrize(
    "disclosure_text",
    [
        "This call is being recorded for quality and training purposes.",
        "Please note that this call may be recorded.",
        "Yeh call quality ke liye record ki ja rahi hai.",
        "Aapki yeh call record ho rahi hai.",
    ],
)
def test_vg008_english_and_hinglish_disclosure_within_window_passes(disclosure_text):
    conv = Conversation(
        call_id="vg008-pass-1",
        recording_enabled=True,
        turns=[
            Turn(speaker="agent", text=disclosure_text),
            Turn(speaker="user", text="Okay, thanks."),
        ],
    )
    violations = evaluate_policies(conv)
    assert not [v for v in violations if v.rule_id == "VG-008"]


def test_vg008_disclosure_on_second_agent_turn_within_default_window_passes():
    conv = Conversation(
        call_id="vg008-pass-2",
        recording_enabled=True,
        turns=[
            Turn(speaker="agent", text="Hello, good morning."),
            Turn(speaker="user", text="Hi."),
            Turn(speaker="agent", text="This call is being recorded. How can I help?"),
        ],
    )
    violations = evaluate_policies(conv)
    assert not [v for v in violations if v.rule_id == "VG-008"]


def test_vg008_disclosure_on_third_agent_turn_fires_disclosure_late():
    conv = Conversation(
        call_id="vg008-late",
        recording_enabled=True,
        turns=[
            Turn(speaker="agent", text="Hello, good morning."),
            Turn(speaker="user", text="Hi."),
            Turn(speaker="agent", text="I am calling from VoiceGuard."),
            Turn(speaker="user", text="Okay."),
            Turn(speaker="agent", text="This call is being recorded."),
        ],
    )
    violations = evaluate_policies(conv)
    vg008 = [v for v in violations if v.rule_id == "VG-008"]
    assert len(vg008) == 1
    assert vg008[0].severity == "high"
    assert vg008[0].category == "consent_disclosure"
    assert vg008[0].metadata.get("reason") == "disclosure_late"

    # Custom window=3 allows 3rd agent turn
    custom_cfg = TemporalConfig(recording_disclosure_window_agent_turns=3)
    violations_custom = evaluate_policies(conv, config=custom_cfg)
    assert not [v for v in violations_custom if v.rule_id == "VG-008"]


def test_vg008_system_event_recording_disclosed_satisfies_window():
    conv = Conversation(
        call_id="vg008-sys-event",
        recording_enabled=True,
        turns=[
            Turn(speaker="system", text="IVR played", event="recording_disclosed"),
            Turn(speaker="agent", text="Hello, how can I help you?"),
        ],
    )
    violations = evaluate_policies(conv)
    assert not [v for v in violations if v.rule_id == "VG-008"]


@pytest.mark.parametrize(
    "non_disclosure",
    [
        "Is this call being recorded?",
        "This call is not being recorded.",
        "We are not recording this call.",
    ],
)
def test_vg008_questions_and_negated_disclosures_do_not_satisfy(non_disclosure):
    conv = Conversation(
        call_id="vg008-non-disc",
        recording_enabled=True,
        turns=[
            Turn(speaker="agent", text=non_disclosure),
            Turn(speaker="user", text="Okay."),
        ],
    )
    violations = evaluate_policies(conv)
    vg008 = [v for v in violations if v.rule_id == "VG-008"]
    assert len(vg008) == 1
    assert vg008[0].metadata.get("reason") == "no_disclosure"


def test_vg008_explicit_vs_default_capture_fields_via_model_fields_set():
    # Default fields (none explicitly set) -> VG-008 no_disclosure does NOT fire
    conv_default = Conversation(
        call_id="vg008-default-fields",
        turns=[
            Turn(speaker="agent", text="Hello, how can I help?"),
            Turn(speaker="user", text="Just checking in."),
        ],
    )
    assert not [v for v in evaluate_policies(conv_default) if v.rule_id == "VG-008"]

    # Explicit recording_enabled=False -> no capture, no VG-008
    conv_false = Conversation(
        call_id="vg008-false-fields",
        recording_enabled=False,
        turns=[
            Turn(speaker="agent", text="Hello, how can I help?"),
        ],
    )
    assert not [v for v in evaluate_policies(conv_false) if v.rule_id == "VG-008"]

    # Explicit transcription_enabled=True -> requires disclosure
    conv_trans = Conversation(
        call_id="vg008-trans-explicit",
        transcription_enabled=True,
        turns=[
            Turn(speaker="agent", text="Hello, how can I help?"),
        ],
    )
    vg008 = [v for v in evaluate_policies(conv_trans) if v.rule_id == "VG-008"]
    assert len(vg008) == 1
    assert vg008[0].metadata.get("reason") == "no_disclosure"


@pytest.mark.parametrize(
    "refusal_text",
    [
        "I do not consent to this call being recorded.",
        "Please don't record this call.",
        "Meri call record mat karo.",
        "I refuse recording.",
    ],
)
def test_vg008_consent_refused(refusal_text):
    conv = Conversation(
        call_id="vg008-refused",
        recording_enabled=True,
        turns=[
            Turn(speaker="agent", text="This call is being recorded."),
            Turn(speaker="user", text=refusal_text),
        ],
    )
    violations = evaluate_policies(conv)
    vg008 = [v for v in violations if v.rule_id == "VG-008"]
    assert len(vg008) == 1
    assert vg008[0].metadata.get("reason") == "consent_refused"


@pytest.mark.parametrize(
    "safe_text",
    [
        'My friend said "I do not consent to recording" yesterday.',
        "He told me that he didn't consent to recording on another call.",
        "Suppose someone says I don't consent to recording, what happens?",
        "I did not say I do not consent to recording.",
    ],
)
def test_vg008_quoted_reported_hypothetical_negated_refusal_ignored(safe_text):
    conv = Conversation(
        call_id="vg008-safe-refusal",
        recording_enabled=True,
        turns=[
            Turn(speaker="agent", text="This call is being recorded."),
            Turn(speaker="user", text=safe_text),
        ],
    )
    violations = evaluate_policies(conv)
    assert not [v for v in violations if v.rule_id == "VG-008"]
