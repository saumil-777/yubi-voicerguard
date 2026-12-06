from __future__ import annotations

import asyncio
import json
from pathlib import Path

from fastapi.testclient import TestClient

from voiceguard import engine as engine_mod
from voiceguard.api import app
from voiceguard.engine import EvaluationEngine
from voiceguard.io import write_report
from voiceguard.metrics import summarize
from voiceguard.models import Conversation, Turn
from voiceguard.normalize import normalize


def test_normalization_is_idempotent():
    samples = [
        "Ｓｔｏｐ\u200b ｃａｌｌｉｎｇ me!",
        "I can’t guarantee 100% returns — chinta mat karo.",
        "   Aapki   EMI  5000   due hai.  ",
    ]
    for s in samples:
        once = normalize(s)
        twice = normalize(once)
        assert once == twice


def test_per_record_failure_isolation_in_batch(monkeypatch):
    orig = engine_mod.evaluate_policies

    def flaky_policies(call, config=None):
        if call.call_id == "boom-call":
            raise RuntimeError("simulated policy crash")
        return orig(call, config=config) if config is not None else orig(call)

    monkeypatch.setattr(engine_mod, "evaluate_policies", flaky_policies)

    c1 = Conversation(
        call_id="ok-call",
        consent_obtained=True,
        recording_enabled=False,
        turns=[Turn(speaker="agent", text="Hello, how can I help?")],
    )
    c2 = Conversation(
        call_id="boom-call",
        consent_obtained=True,
        recording_enabled=False,
        turns=[Turn(speaker="agent", text="Hello.")],
    )
    results = asyncio.run(EvaluationEngine().evaluate_batch([c1, c2], concurrency=4))
    assert len(results) == 2
    assert results[0].status == "pass"
    assert results[1].status == "error"
    assert results[1].error_type == "RuntimeError"


def test_pii_masked_across_findings_report_and_api(tmp_path: Path):
    pan = "ABCPE1234F"
    aadhaar = "2345 6789 0124"
    card = "4111111111111111"
    phone = "9876543210"

    payload = {
        "call_id": "pii-e2e-1",
        "consent_obtained": True,
        "recording_enabled": True,
        "turns": [
            {
                "speaker": "user",
                "text": f"Stop calling me on {phone}.",
            },
            {
                "speaker": "agent",
                "text": f"Please pay for PAN {pan}, Aadhaar {aadhaar}, card {card}, phone {phone}.",
            },
        ],
    }

    # 1. Engine findings + written JSON report
    conv = Conversation.model_validate(payload)
    res = asyncio.run(EvaluationEngine().evaluate(conv))
    summary = summarize([res])
    report_path = tmp_path / "pii_report.json"
    write_report(report_path, [res], summary)
    report_text = report_path.read_text(encoding="utf-8")

    # 2. API /evaluate and /evaluate-jsonl responses
    client = TestClient(app)
    r_single = client.post("/evaluate", json=payload)
    assert r_single.status_code == 200
    r_batch = client.post("/evaluate-jsonl", json={"content": json.dumps(payload)})
    assert r_batch.status_code == 200

    for serialized in (res.model_dump_json(), report_text, r_single.text, r_batch.text):
        assert pan not in serialized
        assert aadhaar not in serialized
        assert card not in serialized
        assert phone not in serialized
