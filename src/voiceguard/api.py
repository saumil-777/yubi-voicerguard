from fastapi import FastAPI, HTTPException
from .models import Conversation
from .engine import EvaluationEngine

app = FastAPI(title="VoiceGuard Safety API", version="0.1.0")
engine = EvaluationEngine()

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
