from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from .engine import EvaluationEngine
from .models import Conversation
from .pii import redact_text, sanitize_error_loc

app = FastAPI(title="VoiceGuard Safety API", version="0.1.0")
engine = EvaluationEngine()


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    """Return sanitized 422 details without echoing raw request input, metadata keys, or PII."""
    sanitized = [
        {
            "loc": sanitize_error_loc(err.get("loc", ())),
            "msg": redact_text(str(err.get("msg", "Validation error"))),
            "type": str(err.get("type", "value_error")),
        }
        for err in exc.errors()
    ]
    return JSONResponse(status_code=422, content={"detail": sanitized})


@app.get("/health")
async def health():
    return {"status": "ok", "unique_calls_evaluated": engine.unique_calls_evaluated}


@app.post("/evaluate")
async def evaluate(call: Conversation):
    try:
        result = await engine.evaluate(call)
        return result.model_dump(mode="json")
    except Exception as exc:
        raise HTTPException(status_code=500, detail="Evaluation failed") from exc
