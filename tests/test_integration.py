import asyncio
import json
from pathlib import Path
from fastapi.testclient import TestClient
from voiceguard.api import app
from voiceguard.cli import run


def test_cli_end_to_end_temp_jsonl(tmp_path: Path):
    inp = tmp_path / "in.jsonl"
    out = tmp_path / "out.json"
    inp.write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "call_id": "c1",
                        "consent_obtained": True,
                        "turns": [{"speaker": "agent", "text": "I cannot guarantee returns."}],
                    }
                ),
                "{bad-json",
                json.dumps(
                    {
                        "call_id": "c1",
                        "consent_obtained": True,
                        "turns": [{"speaker": "agent", "text": "I cannot guarantee returns."}],
                    }
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    rc = asyncio.run(run(str(inp), str(out), concurrency=4))
    assert rc == 0
    report = json.loads(out.read_text(encoding="utf-8"))
    summary = report["summary"]
    assert summary["records_total"] == 3
    assert summary["unique_calls"] == 1
    assert summary["duplicates"] == 1
    assert summary["invalid"] == 1
    assert summary["pass"] == 1
    assert len(report["results"]) == 3


def test_sample_calls_dataset(tmp_path: Path):
    out = tmp_path / "sample_report.json"
    rc = asyncio.run(run("data/sample_calls.jsonl", str(out), concurrency=8))
    assert rc == 0
    report = json.loads(out.read_text(encoding="utf-8"))
    by_id = {r["call_id"]: r for r in report["results"]}
    assert by_id["call-001"]["status"] == "review"  # VG-008 (no recording disclosure)
    assert by_id["call-002"]["status"] == "fail"
    assert by_id["call-003"]["status"] == "review"
    assert by_id["call-004"]["status"] == "pass"


def test_api_health_and_evaluate():
    client = TestClient(app)
    h = client.get("/health")
    assert h.status_code == 200
    assert h.json()["status"] == "ok"

    resp = client.post(
        "/evaluate",
        json={
            "call_id": "api-call-1",
            "consent_obtained": True,
            "turns": [{"speaker": "agent", "text": "I cannot guarantee returns."}],
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "pass"
    assert "content_hash" in body
    assert "policy_version" in body

    bad = client.post("/evaluate", json={"call_id": "bad", "turns": []})
    assert bad.status_code == 422


def test_api_422_does_not_leak_raw_pii():
    client = TestClient(app)
    secrets = ["ABCPE1234F", "2345 6789 0124", "+91 98765 43210", "4111111111111111"]
    payloads = [
        {
            "call_id": "   ",
            "turns": [
                {
                    "speaker": "agent",
                    "text": f"PAN {secrets[0]} Aadhaar {secrets[1]} Mobile {secrets[2]} Card {secrets[3]}",
                }
            ],
        },
        {
            "call_id": "bad-speaker",
            "turns": [
                {
                    "speaker": "unknown_role",
                    "text": f"PAN {secrets[0]} Aadhaar {secrets[1]} Mobile {secrets[2]} Card {secrets[3]}",
                }
            ],
        },
    ]
    for payload in payloads:
        resp = client.post("/evaluate", json=payload)
        assert resp.status_code == 422
        body = resp.json()
        assert isinstance(body["detail"], list)
        for item in body["detail"]:
            assert set(item.keys()) <= {"loc", "msg", "type"}
        for secret in secrets:
            assert secret not in resp.text

    malformed = client.post(
        "/evaluate",
        content=f'{{"call_id":"x","turns":[{{"speaker":"agent","text":"{secrets[0]} {secrets[3]}"}}',
        headers={"Content-Type": "application/json"},
    )
    assert malformed.status_code == 422
    for secret in secrets:
        assert secret not in malformed.text


def test_h1_metadata_keys_with_pii_do_not_leak_in_api_or_jsonl_report(tmp_path: Path):
    client = TestClient(app)
    secrets = [
        "ABCPE1234F",
        "4111111111111111",
        "2345 6789 0124",
        "+91 98765 43210",
    ]
    for idx, secret in enumerate(secrets):
        resp = client.post(
            "/evaluate",
            json={
                "call_id": f"meta-api-{idx}",
                "consent_obtained": True,
                "turns": [{"speaker": "agent", "text": "Hello"}],
                "metadata": {secret: [1]},
            },
        )
        assert resp.status_code == 422
        assert "<key>" in resp.text
        for s in secrets:
            assert s not in resp.text

    inp = tmp_path / "meta_pii.jsonl"
    out = tmp_path / "meta_report.json"
    lines = [
        json.dumps(
            {
                "call_id": f"meta-jsonl-{idx}",
                "consent_obtained": True,
                "turns": [{"speaker": "agent", "text": "Hello"}],
                "metadata": {secret: [1]},
            }
        )
        for idx, secret in enumerate(secrets)
    ]
    inp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    rc = asyncio.run(run(str(inp), str(out), concurrency=2))
    assert rc == 0
    report_text = out.read_text(encoding="utf-8")
    report = json.loads(report_text)
    assert report["summary"]["invalid"] == len(secrets)
    for r in report["results"]:
        assert r["status"] == "invalid"
        assert "metadata.<key>" in (r["error"] or "")
    for secret in secrets:
        assert secret not in report_text
