from __future__ import annotations
from datetime import datetime, timezone
from typing import Literal
from pydantic import BaseModel, Field, ConfigDict

class Turn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    speaker: Literal["user", "agent", "system"]
    text: str = Field(min_length=1, max_length=20_000)
    timestamp: datetime | None = None

class Conversation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    call_id: str = Field(min_length=1, max_length=128)
    turns: list[Turn] = Field(min_length=1, max_length=2_000)
    consent_obtained: bool = False
    recording_enabled: bool = False
    transcription_enabled: bool = True
    account_id: str | None = Field(default=None, max_length=128)
    metadata: dict[str, str | int | float | bool | None] = Field(default_factory=dict)

class Violation(BaseModel):
    rule_id: str
    severity: Literal["critical", "high", "medium", "low"]
    category: str
    message: str
    turn_index: int | None = None
    evidence: str | None = None

class EvaluationResult(BaseModel):
    call_id: str
    status: Literal["pass", "review", "fail", "invalid"]
    violations: list[Violation]
    evaluated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    duration_ms: float = 0.0

    @property
    def violation_count(self) -> int:
        return len(self.violations)
