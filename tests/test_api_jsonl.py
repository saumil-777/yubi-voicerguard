from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from voiceguard.api import app

client = TestClient(app)


def test_health_endpoint():
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert isinstance(body["unique_calls_evaluated"], int)


def test_get_policies_returns_all_ten_rules():
    resp = client.get("/policies")
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["rules"]) == 10
    assert [r["id"] for r in body["rules"]] == [f"VG-{i:03d}" for i in range(1, 11)]


def test_evaluate_valid_request_and_critical_not_downgraded():
    resp = client.post(
        "/evaluate",
        json={
            "call_id": "api-crit-1",
            "consent_obtained": False,
            "recording_enabled": True,
            "turns": [
                {"speaker": "agent", "text": "This call is being recorded. Returns are guaranteed."}
            ],
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "fail"
    assert any(v["severity"] == "critical" for v in body["violations"])


def test_evaluate_invalid_json_and_schema_never_pass():
    bad_json = client.post(
        "/evaluate",
        content=b"{not-json",
        headers={"Content-Type": "application/json"},
    )
    assert bad_json.status_code == 422

    bad_schema = client.post("/evaluate", json={"call_id": "x", "turns": "not-a-list"})
    assert bad_schema.status_code == 422
    assert bad_schema.json().get("status") != "pass"


def test_evaluate_jsonl_matches_sample_and_handles_malformed_lines():
    sample = Path("data/sample_calls.jsonl").read_text(encoding="utf-8")
    malformed = sample + "\n{not valid json}\n"
    resp = client.post("/evaluate-jsonl", json={"content": malformed})
    assert resp.status_code == 200
    body = resp.json()
    summary = body["summary"]
    assert summary["records_total"] == 5
    assert summary["unique_calls"] == 4
    assert summary["invalid"] == 1
    assert summary["pass"] == 1
    assert summary["review"] == 2
    assert summary["fail"] == 1
    assert len(body["invalid_records"]) == 1
    assert body["invalid_records"][0]["status"] == "invalid"


def test_evaluate_jsonl_empty_body_rejected():
    resp = client.post("/evaluate-jsonl", json={"content": "   "})
    assert resp.status_code == 400
