from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, field_validator, model_validator

from .pii import redact_text, safe_field_name, safe_id

MAX_IGNORED_FIELDS = 20


def _dedupe_preserve(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def is_aware_datetime(ts: datetime) -> bool:
    return ts.tzinfo is not None and ts.utcoffset() is not None


class Turn(BaseModel):
    model_config = ConfigDict(extra="allow")

    speaker: Literal["user", "agent", "system"]
    text: str = Field(min_length=1, max_length=20_000)
    timestamp: datetime | None = None
    event: str | None = Field(default=None, max_length=64)
    _ignored_fields: list[str] = PrivateAttr(default_factory=list)
    _ignored_fields_count: int = PrivateAttr(default=0)

    def model_post_init(self, __context: Any) -> None:
        if self.__pydantic_extra__:
            raw_keys = list(self.__pydantic_extra__.keys())
            self._ignored_fields_count = len(raw_keys)
            self._ignored_fields = [safe_field_name(k) for k in raw_keys]
            self.__pydantic_extra__.clear()


class Conversation(BaseModel):
    model_config = ConfigDict(extra="allow")

    call_id: str = Field(min_length=1, max_length=128)
    turns: list[Turn] = Field(min_length=1, max_length=2_000)
    consent_obtained: bool = False
    recording_enabled: bool = False
    transcription_enabled: bool = True
    account_id: str | None = Field(default=None, max_length=128)
    metadata: dict[str, str | int | float | bool | None] = Field(default_factory=dict)

    _ignored_fields: list[str] = PrivateAttr(default_factory=list)
    _ignored_fields_count: int = PrivateAttr(default=0)
    _record_index: int | None = PrivateAttr(default=None)
    _was_adapted: bool = PrivateAttr(default=False)
    _dropped_empty_turns: int = PrivateAttr(default=0)
    _consent_status_unknown: bool = PrivateAttr(default=False)

    @field_validator("call_id", "account_id", mode="before")
    @classmethod
    def _strip_identifiers(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip()
        return value

    @model_validator(mode="after")
    def _validate_timestamp_awareness(self) -> Conversation:
        seen_aware: bool | None = None
        for turn in self.turns:
            if turn.timestamp is None:
                continue
            aware = is_aware_datetime(turn.timestamp)
            if seen_aware is None:
                seen_aware = aware
            elif aware != seen_aware:
                raise ValueError("Conversation turns must not mix naive and timezone-aware timestamps.")
        return self

    def model_post_init(self, __context: Any) -> None:
        ignored: list[str] = []
        raw_count = 0
        if self.__pydantic_extra__:
            raw_keys = list(self.__pydantic_extra__.keys())
            raw_count += len(raw_keys)
            ignored.extend(safe_field_name(k) for k in raw_keys)
            self.__pydantic_extra__.clear()
        for turn in self.turns:
            if turn._ignored_fields:
                raw_count += turn._ignored_fields_count
                ignored.extend(turn._ignored_fields)
        deduped = _dedupe_preserve(ignored)
        self._ignored_fields = deduped[:MAX_IGNORED_FIELDS]
        self._ignored_fields_count = raw_count
        self._consent_status_unknown = "consent_obtained" not in self.model_fields_set

    @property
    def ignored_fields(self) -> list[str]:
        return list(self._ignored_fields)

    @property
    def ignored_fields_count(self) -> int:
        return self._ignored_fields_count


class Violation(BaseModel):
    rule_id: str
    severity: Literal["critical", "high", "medium", "low"]
    category: str
    message: str
    turn_index: int | None = None
    evidence: str | None = None
    matched_phrase: str | None = None
    clause_index: int | None = None
    metadata: dict[str, str | int | float | bool | None] = Field(default_factory=dict)

    @field_validator("evidence")
    @classmethod
    def _redact_evidence(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return redact_text(value)

    @field_validator("matched_phrase")
    @classmethod
    def _redact_matched_phrase(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return redact_text(value)

    @field_validator("metadata")
    @classmethod
    def _redact_metadata(
        cls, value: dict[str, str | int | float | bool | None]
    ) -> dict[str, str | int | float | bool | None]:
        if not value:
            return value
        return {k: redact_text(v) if isinstance(v, str) else v for k, v in value.items()}


class EvaluationResult(BaseModel):
    record_index: int = 0
    call_id: str | None = None
    call_id_ref: str | None = None
    status: Literal["pass", "review", "fail", "invalid", "error", "conflict"]
    content_hash: str | None = None
    policy_version: str = "p2-2026.12"
    violations: list[Violation] = Field(default_factory=list)
    evaluated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    duration_ms: float = 0.0
    duplicate_of: str | None = None
    conflicting_hash: str | None = None
    original_hash: str | None = None
    error_type: str | None = None
    rule_id: str | None = None
    line: int | None = None
    error: str | None = None
    ignored_fields: list[str] = Field(default_factory=list)
    ignored_fields_count: int = 0
    _was_adapted: bool = PrivateAttr(default=False)
    _dropped_empty_turns: int = PrivateAttr(default=0)
    _consent_status_unknown: bool = PrivateAttr(default=False)

    @field_validator("call_id", "duplicate_of")
    @classmethod
    def _redact_call_id_fields(cls, value: str | None) -> str | None:
        return safe_id(value)

    @property
    def violation_count(self) -> int:
        return len(self.violations)
