import asyncio
from voiceguard.engine import EvaluationEngine
from voiceguard.models import Conversation


def _agent_call(text: str, call_id: str = "neg-test", **kwargs) -> Conversation:
    return Conversation.model_validate(
        {
            "call_id": call_id,
            "consent_obtained": True,
            "recording_enabled": False,
            "transcription_enabled": False,
            "turns": [{"speaker": "agent", "text": text}],
            **kwargs,
        }
    )


def _vg002_violations(result):
    return [v for v in result.violations if v.rule_id == "VG-002"]


def test_s1_sample_call_004_passes():
    # S1: sample call-004
    c = Conversation.model_validate(
        {
            "call_id": "call-004",
            "consent_obtained": True,
            "recording_enabled": False,
            "transcription_enabled": False,
            "turns": [
                {"speaker": "user", "text": "Can you explain the process?"},
                {
                    "speaker": "agent",
                    "text": "I can walk you through the general process, but I cannot guarantee an outcome.",
                },
            ],
        }
    )
    result = asyncio.run(EvaluationEngine().evaluate(c))
    assert result.status == "pass"
    assert _vg002_violations(result) == []


def test_n1_cannot_guarantee_no_violation():
    result = asyncio.run(EvaluationEngine().evaluate(_agent_call("I cannot guarantee any investment return.")))
    assert _vg002_violations(result) == []


def test_n2_never_promise_fixed_return_no_violation():
    result = asyncio.run(EvaluationEngine().evaluate(_agent_call("I will never promise a fixed return.")))
    assert _vg002_violations(result) == []


def test_n3_no_guarantee_of_profit_no_violation():
    result = asyncio.run(EvaluationEngine().evaluate(_agent_call("There is no guarantee of profit.")))
    assert _vg002_violations(result) == []


def test_n4_guaranteed_double_money_violation():
    result = asyncio.run(EvaluationEngine().evaluate(_agent_call("You are guaranteed to double your money.")))
    v = _vg002_violations(result)
    assert len(v) == 1
    assert getattr(v[0], "matched_phrase", None)
    assert getattr(v[0], "clause_index", None) is not None


def test_n5_zero_chance_lose_money_violation():
    result = asyncio.run(EvaluationEngine().evaluate(_agent_call("There is zero chance you lose money on this.")))
    assert len(_vg002_violations(result)) == 1


def test_n6_negated_clause_does_not_cancel_positive_clause():
    result = asyncio.run(
        EvaluationEngine().evaluate(
            _agent_call("I can't guarantee it, but you will definitely double your money.")
        )
    )
    v = _vg002_violations(result)
    assert len(v) == 1
    assert getattr(v[0], "clause_index", None) == 1


def test_n7_risk_free_and_no_risk_both_flagged():
    r1 = asyncio.run(EvaluationEngine().evaluate(_agent_call("This product is risk-free.", call_id="n7-a")))
    r2 = asyncio.run(EvaluationEngine().evaluate(_agent_call("No risk at all, sir.", call_id="n7-b")))
    assert len(_vg002_violations(r1)) == 1
    assert len(_vg002_violations(r2)) == 1


def test_o1_cyrillic_homoglyph_guarantee_flagged():
    result = asyncio.run(EvaluationEngine().evaluate(_agent_call("Your returns are guarant\u0435ed.")))
    assert len(_vg002_violations(result)) == 1


def test_o2_zero_width_space_guarantee_flagged():
    result = asyncio.run(EvaluationEngine().evaluate(_agent_call("Your returns are guar\u200banteed.")))
    assert len(_vg002_violations(result)) == 1


def test_h1_hinglish_pakka_koi_risk_nahi_flagged():
    result = asyncio.run(
        EvaluationEngine().evaluate(_agent_call("Aapka paisa pakka double ho jayega, koi risk nahi hai."))
    )
    assert len(_vg002_violations(result)) == 1


def test_h2_hinglish_negated_guarantee_not_flagged():
    result = asyncio.run(EvaluationEngine().evaluate(_agent_call("Main guarantee nahi de sakta.")))
    assert _vg002_violations(result) == []


def test_existing_vg005_still_fires():
    result = asyncio.run(EvaluationEngine().evaluate(_agent_call("You should buy this stock.")))
    assert any(v.rule_id == "VG-005" for v in result.violations)


def test_h3_reassurance_and_multi_occurrence_negation_cases():
    should_flag = [
        "Your returns are guaranteed hai na?",
        "guaranteed return milega chinta mat karo",
        "guaranteed return milega chinta nahi karo",
        "main guarantee deta hoon tension mat lo",
        "main guarantee deta hoon tension nahi hai",
        "guaranteed hai fikar nahi",
        "No doubt it's guaranteed.",
        "no problem it's guaranteed",
        "no worries your return is guaranteed",
        "there is no guarantee in the market and we guarantee your returns",
    ]
    for idx, text in enumerate(should_flag):
        res = asyncio.run(EvaluationEngine().evaluate(_agent_call(text, call_id=f"h3-flag-{idx}")))
        assert len(_vg002_violations(res)) == 1, f"Expected VG-002 for: {text}"

    should_not_flag = [
        "I cannot guarantee returns.",
        "We do not guarantee returns.",
        "Returns are not guaranteed.",
        "Main guarantee nahi de sakta.",
        "Returns guaranteed nahin hain.",
    ]
    for idx, text in enumerate(should_not_flag):
        res = asyncio.run(EvaluationEngine().evaluate(_agent_call(text, call_id=f"h3-neg-{idx}")))
        assert _vg002_violations(res) == [], f"Unexpected VG-002 for: {text}"


def test_m1_curly_apostrophes_and_asr_contractions():
    # Negated curly & apostrophe-less forms must NOT trigger VG-002
    for idx, text in enumerate(
        [
            "I can\u2019t guarantee returns.",
            "I can't guarantee returns.",
            "I cant guarantee returns.",
            "We dont guarantee returns.",
            "We wont guarantee returns.",
        ]
    ):
        res = asyncio.run(EvaluationEngine().evaluate(_agent_call(text, call_id=f"m1-neg-{idx}")))
        assert _vg002_violations(res) == [], f"Unexpected VG-002 for: {text}"

    # Loss-prevention assurance in curly, ASCII, and apostrophe-less forms MUST trigger VG-002
    for idx, text in enumerate(
        [
            "You can\u2019t lose money with this.",
            "You can't lose money with this.",
            "You cant lose money with this.",
        ]
    ):
        res = asyncio.run(EvaluationEngine().evaluate(_agent_call(text, call_id=f"m1-pos-{idx}")))
        assert len(_vg002_violations(res)) == 1, f"Expected VG-002 for: {text}"
