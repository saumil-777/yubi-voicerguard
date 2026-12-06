from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path

from pydantic import ValidationError

from .adapters import adapt_record_checked
from .models import Conversation, EvaluationResult
from .pii import call_id_ref, redact_text, safe_id, sanitize_error_loc
from .policies import POLICY_VERSION


def _short_validation_error(exc: ValidationError) -> str:
    parts: list[str] = []
    for err in exc.errors()[:3]:
        loc = ".".join(sanitize_error_loc(err.get("loc", ())))
        msg = redact_text(str(err.get("msg", "validation error")))
        parts.append(f"{loc}: {msg}" if loc else msg)
    return "; ".join(parts) or "Schema validation failed"


def _extract_raw_call_id(raw: dict) -> str | None:
    cid = raw.get("call_id")
    if type(cid) is int:
        return str(cid)[:128]
    if isinstance(cid, str):
        stripped = cid.strip()
        if stripped:
            return stripped[:128]
    return None


def _recover_call_id(raw: dict) -> str | None:
    return safe_id(_extract_raw_call_id(raw))


def load_jsonl_lines(lines: Iterable[bytes]) -> list[Conversation | EvaluationResult]:
    """Load every non-blank JSONL line in order, adapting aliases and isolating invalid rows."""
    records: list[Conversation | EvaluationResult] = []
    for line_no, raw_bytes in enumerate(lines, 1):
            if not raw_bytes.strip():
                continue
            encoding = "utf-8-sig" if line_no == 1 else "utf-8"
            try:
                line = raw_bytes.decode(encoding)
            except UnicodeDecodeError as exc:
                records.append(
                    EvaluationResult(
                        record_index=line_no,
                        line=line_no,
                        call_id=None,
                        call_id_ref=None,
                        status="invalid",
                        content_hash=None,
                        policy_version=POLICY_VERSION,
                        error=f"Invalid UTF-8 encoding at byte {exc.start}",
                    )
                )
                continue

            if not line.strip():
                continue

            try:
                raw = json.loads(line)
            except json.JSONDecodeError as exc:
                records.append(
                    EvaluationResult(
                        record_index=line_no,
                        line=line_no,
                        call_id=None,
                        call_id_ref=None,
                        status="invalid",
                        content_hash=None,
                        policy_version=POLICY_VERSION,
                        error=f"Malformed JSON: {exc.msg} (pos {exc.pos})",
                    )
                )
                continue

            if not isinstance(raw, dict):
                records.append(
                    EvaluationResult(
                        record_index=line_no,
                        line=line_no,
                        call_id=None,
                        call_id_ref=None,
                        status="invalid",
                        content_hash=None,
                        policy_version=POLICY_VERSION,
                        error=f"Expected JSON object, got {type(raw).__name__}",
                    )
                )
                continue

            adapted = adapt_record_checked(raw)
            if adapted.ambiguous:
                raw_cid = _extract_raw_call_id(raw)
                records.append(
                    EvaluationResult(
                        record_index=line_no,
                        line=line_no,
                        call_id=safe_id(raw_cid),
                        call_id_ref=call_id_ref(raw_cid),
                        status="invalid",
                        content_hash=None,
                        policy_version=POLICY_VERSION,
                        error=f"ambiguous input: conflicting values for {', '.join(adapted.ambiguous)}",
                    )
                )
                continue

            canonical = adapted.record
            try:
                call = Conversation.model_validate(canonical)
                call._record_index = line_no
                call._was_adapted = adapted.was_adapted
                call._dropped_empty_turns = adapted.dropped_empty_turns
                records.append(call)
            except ValidationError as exc:
                raw_cid = _extract_raw_call_id(canonical)
                invalid_res = EvaluationResult(
                    record_index=line_no,
                    line=line_no,
                    call_id=safe_id(raw_cid),
                    call_id_ref=call_id_ref(raw_cid),
                    status="invalid",
                    content_hash=None,
                    policy_version=POLICY_VERSION,
                    error=_short_validation_error(exc),
                )
                invalid_res._was_adapted = adapted.was_adapted
                invalid_res._dropped_empty_turns = adapted.dropped_empty_turns
                records.append(invalid_res)
    return records


def load_jsonl(path: str | Path) -> list[Conversation | EvaluationResult]:
    """Load every non-blank JSONL line from a file path."""
    with Path(path).open("rb") as f:
        return load_jsonl_lines(f)


def load_jsonl_bytes(data: bytes) -> list[Conversation | EvaluationResult]:
    """Load every non-blank JSONL line from raw bytes."""
    return load_jsonl_lines(data.splitlines(keepends=True))


def write_report(path: str | Path, results: list[EvaluationResult], summary: dict) -> None:
    invalid_records = [r.model_dump(mode="json") for r in results if r.status == "invalid"]
    payload = {
        "summary": summary,
        "invalid_records": invalid_records,
        "results": [r.model_dump(mode="json") for r in results],
    }
    Path(path).write_text(json.dumps(payload, indent=2), encoding="utf-8")
