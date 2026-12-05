from __future__ import annotations
import asyncio
import time
from collections.abc import Iterable
from .models import Conversation, EvaluationResult
from .policies import evaluate_policies

class EvaluationEngine:
    """Deterministic evaluator with idempotency and bounded batch concurrency."""
    def __init__(self) -> None:
        self._seen: dict[str, EvaluationResult] = {}
        self._lock = asyncio.Lock()

    async def evaluate(self, call: Conversation) -> EvaluationResult:
        async with self._lock:
            cached = self._seen.get(call.call_id)
            if cached is not None:
                return cached.model_copy(deep=True)
        started = time.perf_counter()
        violations = evaluate_policies(call)
        critical = any(v.severity == "critical" for v in violations)
        high = any(v.severity == "high" for v in violations)
        status = "fail" if critical else ("review" if high or violations else "pass")
        result = EvaluationResult(call_id=call.call_id, status=status, violations=violations,
                                  duration_ms=(time.perf_counter() - started) * 1000)
        async with self._lock:
            # First completed evaluation wins; repeated call IDs are idempotent.
            result = self._seen.setdefault(call.call_id, result)
            return result.model_copy(deep=True)

    async def evaluate_batch(self, calls: Iterable[Conversation], concurrency: int = 64) -> list[EvaluationResult]:
        if concurrency < 1:
            raise ValueError("concurrency must be >= 1")
        semaphore = asyncio.Semaphore(concurrency)
        async def bounded(call: Conversation) -> EvaluationResult:
            async with semaphore:
                return await self.evaluate(call)
        return await asyncio.gather(*(bounded(call) for call in calls))

    @property
    def unique_calls_evaluated(self) -> int:
        return len(self._seen)
