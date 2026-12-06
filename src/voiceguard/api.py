import json
import time
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from .adapters import adapt_record_checked
from .engine import EvaluationEngine
from .io import load_jsonl_bytes
from .metrics import summarize
from .models import Conversation
from .pii import redact_text, sanitize_error_loc
from .policies import POLICY_VERSION, RULES

app = FastAPI(title="VoiceGuard Safety API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)
engine = EvaluationEngine()


def _sanitized_422(errors: list[dict[str, Any]], *, prefix_body: bool = False) -> JSONResponse:
    sanitized = [
        {
            "loc": (["body"] if prefix_body else []) + sanitize_error_loc(err.get("loc", ())),
            "msg": redact_text(str(err.get("msg", "Validation error"))),
            "type": str(err.get("type", "value_error")),
        }
        for err in errors
    ]
    return JSONResponse(status_code=422, content={"detail": sanitized})


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    """Return sanitized 422 details without echoing raw request input, metadata keys, or PII."""
    return _sanitized_422(exc.errors())


@app.get("/health")
async def health():
    return {"status": "ok", "unique_calls_evaluated": engine.unique_calls_evaluated}


@app.get("/policies")
async def get_policies():
    return {
        "policy_version": POLICY_VERSION,
        "rules": [{"id": rule_id, "description": desc} for rule_id, desc in RULES.items()],
    }


@app.post("/evaluate-jsonl")
async def evaluate_jsonl(request: Request):
    raw_body = await request.body()
    if not raw_body.strip():
        raise HTTPException(status_code=400, detail="Empty JSONL payload")

    content_type = request.headers.get("content-type", "")
    if "application/json" in content_type:
        try:
            parsed = json.loads(raw_body)
        except json.JSONDecodeError as exc:
            raise HTTPException(status_code=400, detail="Invalid JSON payload") from exc
        if isinstance(parsed, dict) and isinstance(parsed.get("content"), str):
            raw_bytes = parsed["content"].encode("utf-8")
        else:
            raise HTTPException(status_code=400, detail="Expected {\"content\": \"<jsonl>\"} or raw JSONL body")
    else:
        raw_bytes = raw_body

    if not raw_bytes.strip():
        raise HTTPException(status_code=400, detail="Empty JSONL payload")

    records = load_jsonl_bytes(raw_bytes)
    batch_engine = EvaluationEngine()
    started = time.perf_counter()
    results = await batch_engine.evaluate_batch(records)
    elapsed = time.perf_counter() - started
    summary = summarize(results)
    summary["wall_time_seconds"] = round(elapsed, 4)
    summary["throughput_calls_per_second"] = round(len(results) / elapsed, 2) if elapsed else 0
    serialized_results = [r.model_dump(mode="json") for r in results]
    invalid_records = [r for r in serialized_results if r["status"] == "invalid"]
    return {
        "policy_version": POLICY_VERSION,
        "summary": summary,
        "invalid_records": invalid_records,
        "results": serialized_results,
    }


@app.post("/evaluate")
async def evaluate(payload: dict[str, Any]):
    adapted = adapt_record_checked(payload)
    if adapted.ambiguous:
        return JSONResponse(
            status_code=422,
            content={
                "detail": [
                    {
                        "loc": ["body"],
                        "msg": f"ambiguous input: conflicting values for {', '.join(adapted.ambiguous)}",
                        "type": "ambiguous_input",
                    }
                ]
            },
        )

    try:
        call = Conversation.model_validate(adapted.record)
    except ValidationError as exc:
        return _sanitized_422(exc.errors(), prefix_body=True)

    call._was_adapted = adapted.was_adapted
    call._dropped_empty_turns = adapted.dropped_empty_turns
    try:
        result = await engine.evaluate(call)
        return result.model_dump(mode="json")
    except Exception as exc:
        raise HTTPException(status_code=500, detail="Evaluation failed") from exc
