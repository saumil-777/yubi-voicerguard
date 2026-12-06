from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from .adapters import adapt_record_with_stats
from .engine import EvaluationEngine
from .models import Conversation
from .pii import redact_text, sanitize_error_loc

app = FastAPI(title="VoiceGuard Safety API", version="0.1.0")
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


@app.post("/evaluate")
async def evaluate(payload: dict[str, Any]):
    canonical, was_adapted, dropped_empty_turns = adapt_record_with_stats(payload)
    try:
        call = Conversation.model_validate(canonical)
    except ValidationError as exc:
        return _sanitized_422(exc.errors(), prefix_body=True)

    call._was_adapted = was_adapted
    call._dropped_empty_turns = dropped_empty_turns
    try:
        result = await engine.evaluate(call)
        return result.model_dump(mode="json")
    except Exception as exc:
        raise HTTPException(status_code=500, detail="Evaluation failed") from exc
