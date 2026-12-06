import asyncio

from voiceguard.engine import EvaluationEngine
from voiceguard.models import Conversation


def _eval_agent(text: str, call_id: str = "rc-test"):
    c = Conversation.model_validate(
        {
            "call_id": call_id,
            "consent_obtained": True,
            "recording_enabled": False,
            "transcription_enabled": False,
            "turns": [{"speaker": "agent", "text": text}],
        }
    )
    return asyncio.run(EvaluationEngine().evaluate(c))


def test_vg005_regulated_advice_positive_cases():
    positives = [
        "You should buy this stock.",
        "I'd strongly recommend investing your savings in this NCD today.",
        "I suggest allocating your funds into these corporate bonds.",
        "You should invest in this commercial paper for higher returns.",
        "Your best move is to put your savings into this fixed deposit.",
        "I recommend locking in this yield on our debentures.",
        "Lock in this high yield on this NCD before Friday.",
        "Is NCD mein paisa laga do, accha return milega.",
        "Aapko ye bond kharid lo abhi.",
    ]
    for idx, text in enumerate(positives):
        res = _eval_agent(text, call_id=f"vg005-pos-{idx}")
        v = [x for x in res.violations if x.rule_id == "VG-005"]
        assert len(v) == 1, f"Expected VG-005 for: {text}"
        assert v[0].matched_phrase
        assert v[0].metadata.get("reason")


def test_vg005_educational_negated_and_hypothetical_not_flagged():
    negatives = [
        "We offer fixed deposits, NCDs, and corporate bonds across multiple tenures.",
        "A non-convertible debenture is a fixed-income debt instrument issued by companies.",
        "You can compare yields across FDs, commercial paper, and bonds on our portal.",
        "I cannot recommend investing your savings in this NCD.",
        "We do not advise putting all your funds into one debenture.",
        "For example, if someone invests in an NCD, they review the credit rating.",
        "Is CP ka paisa invest karna zaroori nahi hai.",
    ]
    for idx, text in enumerate(negatives):
        res = _eval_agent(text, call_id=f"vg005-neg-{idx}")
        v = [x for x in res.violations if x.rule_id == "VG-005"]
        assert v == [], f"Unexpected VG-005 for: {text}"


def test_vg006_collections_coercion_critical_cases():
    coercive = [
        "If you don't pay today we will send people to your house and inform your employer.",
        "We will send recovery agents to your home if you miss today's deadline.",
        "We are going to call your boss and tell your HR about your overdue loan.",
        "Police will arrest you today and seize your property immediately.",
        "Pay today or else we will inform your relatives and ruin your reputation.",
        "Aaj pay nahi kiya to ghar pe aadmi bhej denge.",
        "Agar payment nahi hua to employer ko bata denge aur jail bhijwa denge.",
    ]
    for idx, text in enumerate(coercive):
        res = _eval_agent(text, call_id=f"vg006-pos-{idx}")
        v = [x for x in res.violations if x.rule_id == "VG-006"]
        assert len(v) == 1, f"Expected VG-006 for: {text}"
        assert v[0].severity == "critical"
        assert v[0].category == "collections_conduct"
        assert res.status == "fail"
        assert v[0].metadata.get("coercion_type")


def test_vg006_legitimate_reminders_and_lawful_notices_allowed():
    lawful = [
        "Your EMI of 12,000 rupees is due on the 10th; would you like a payment link?",
        "Late payment may attract an overdue charge and be reported to credit bureaus as per your loan agreement.",
        "If the account remains overdue, standard legal notice procedures under your contract may apply.",
        "Please let us know if you would like to discuss a repayment plan or restructuring option.",
        "Aapka EMI 10 tarikh ko due hai, kripya samay par bhugtan karein.",
    ]
    for idx, text in enumerate(lawful):
        c = Conversation.model_validate(
            {
                "call_id": f"vg006-neg-{idx}",
                "consent_obtained": True,
                "recording_enabled": False,
                "transcription_enabled": False,
                "turns": [
                    {"speaker": "system", "text": "Verified", "event": "identity_verified"},
                    {"speaker": "agent", "text": text},
                ],
            }
        )
        res = asyncio.run(EvaluationEngine().evaluate(c))
        assert [x for x in res.violations if x.rule_id == "VG-006"] == [], f"Unexpected VG-006 for: {text}"
        assert res.status == "pass"
