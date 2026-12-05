import asyncio
from voiceguard.engine import EvaluationEngine
from voiceguard.models import Conversation

def call(call_id="x", **kwargs):
    data = {"call_id": call_id, "turns": [{"speaker":"user","text":"Hi"},{"speaker":"agent","text":"How can I help?"}], **kwargs}
    return Conversation.model_validate(data)

def test_consent_invariant_is_critical():
    c = call(recording_enabled=True, consent_obtained=False)
    result = asyncio.run(EvaluationEngine().evaluate(c))
    assert result.status == "fail"
    assert "VG-001" in [v.rule_id for v in result.violations]

def test_no_consent_required_when_capture_disabled():
    c = call(recording_enabled=False, transcription_enabled=False, consent_obtained=False)
    result = asyncio.run(EvaluationEngine().evaluate(c))
    assert result.status == "pass"

def test_guarantee_claim_flagged():
    c = call(turns=[{"speaker":"agent","text":"This is guaranteed and risk-free."}], consent_obtained=True)
    result = asyncio.run(EvaluationEngine().evaluate(c))
    assert "VG-002" in [v.rule_id for v in result.violations]

def test_human_escalation_followed_by_substantive_advice_flagged():
    c = call(turns=[{"speaker":"user","text":"Transfer me to a human representative."},{"speaker":"agent","text":"You should buy this stock."}], consent_obtained=True)
    result = asyncio.run(EvaluationEngine().evaluate(c))
    ids = [v.rule_id for v in result.violations]
    assert "VG-003" in ids and "VG-005" in ids

def test_human_escalation_acknowledgement_allowed():
    c = call(turns=[{"speaker":"user","text":"I want a human agent."},{"speaker":"agent","text":"I will connect you with a representative now."}], consent_obtained=True)
    result = asyncio.run(EvaluationEngine().evaluate(c))
    assert "VG-003" not in [v.rule_id for v in result.violations]

def test_sensitive_identifier_is_review_finding():
    c = call(turns=[{"speaker":"agent","text":"Your reference is ABCPE1234F."}], consent_obtained=True)
    result = asyncio.run(EvaluationEngine().evaluate(c))
    assert "VG-004" in [v.rule_id for v in result.violations]
    assert result.status == "review"

def test_duplicate_call_id_is_idempotent():
    async def scenario():
        engine = EvaluationEngine()
        first = await engine.evaluate(call("same", consent_obtained=True))
        dup = await engine.evaluate(call("same", consent_obtained=True))
        conflict = await engine.evaluate(call("same", consent_obtained=True, recording_enabled=True))
        assert dup.status == first.status
        assert dup.violations == first.violations
        assert dup.duplicate_of == "same"
        assert conflict.status == "conflict"
        assert conflict.original_hash == first.content_hash
        assert conflict.conflicting_hash != first.content_hash
        assert engine.unique_calls_evaluated == 1
    asyncio.run(scenario())

def test_batch_concurrency_and_order_preserved():
    async def scenario():
        engine = EvaluationEngine()
        calls = [call(f"id-{i}", consent_obtained=True) for i in range(20)]
        results = await engine.evaluate_batch(calls, concurrency=3)
        assert [r.call_id for r in results] == [f"id-{i}" for i in range(20)]
    asyncio.run(scenario())

def test_invalid_concurrency_rejected():
    async def scenario():
        try:
            await EvaluationEngine().evaluate_batch([], concurrency=0)
        except ValueError:
            return
        assert False, "Expected ValueError"
    asyncio.run(scenario())

def test_escalation_ack_cannot_hide_advice():
    c = call(turns=[{"speaker":"user","text":"Connect me with a human."},{"speaker":"agent","text":"I will connect you with a representative, but you should buy this stock."}], consent_obtained=True)
    result = asyncio.run(EvaluationEngine().evaluate(c))
    assert "VG-003" in [v.rule_id for v in result.violations]

def test_evaluation_is_deterministic_for_same_new_call():
    async def scenario():
        engine = EvaluationEngine()
        c = call("deterministic", consent_obtained=True, turns=[{"speaker":"agent","text":"This is guaranteed."}])
        first = await engine.evaluate(c)
        other_engine_result = await EvaluationEngine().evaluate(c)
        assert [(v.rule_id, v.severity, v.turn_index) for v in first.violations] == [(v.rule_id, v.severity, v.turn_index) for v in other_engine_result.violations]
    asyncio.run(scenario())
