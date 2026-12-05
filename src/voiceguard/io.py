from __future__ import annotations
import json
from pathlib import Path
from pydantic import ValidationError
from .models import Conversation

def load_jsonl(path: str | Path) -> tuple[list[Conversation], list[dict]]:
    calls: list[Conversation] = []
    errors: list[dict] = []
    with Path(path).open(encoding="utf-8") as f:
        for line_no, line in enumerate(f, 1):
            if not line.strip(): continue
            try:
                calls.append(Conversation.model_validate(json.loads(line)))
            except (json.JSONDecodeError, ValidationError) as exc:
                errors.append({"line": line_no, "error": str(exc)})
    return calls, errors

def write_report(path: str | Path, results: list, errors: list[dict], summary: dict) -> None:
    payload = {"summary": summary, "invalid_records": errors,
               "results": [r.model_dump(mode="json") for r in results]}
    Path(path).write_text(json.dumps(payload, indent=2), encoding="utf-8")
