from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Iterable

from .hashing import content_hash
from .models import Conversation, EvaluationResult, Violation, is_aware_datetime
from .pii import call_id_ref, safe_id
from .policies import POLICY_VERSION, evaluate_policies, status_for
from .temporal import DEFAULT_CONFIG, TemporalConfig

logger = logging.getLogger("voiceguard")


def _has_mixed_timestamp_awareness(call: Conversation) -> bool:
    seen_aware: bool | None = None
    for turn in call.turns:
        if turn.timestamp is None:
            continue
        aware = is_aware_datetime(turn.timestamp)
        if seen_aware is None:
            seen_aware = aware
        elif aware != seen_aware:
            return True
    return False


class EvaluationEngine:
    """Deterministic evaluator with content-hash idempotency, conflict detection, and bounded concurrency."""

    def __init__(self, temporal_config: TemporalConfig = DEFAULT_CONFIG) -> None:
        if not isinstance(temporal_config, TemporalConfig):
            raise ValueError("temporal_config must be a TemporalConfig instance")
        self._temporal_config = temporal_config
        self._seen: dict[str, tuple[str, EvaluationResult]] = {}
        self._lock = asyncio.Lock()

    def _clone_result(
        self,
        source: EvaluationResult,
        *,
        rec_idx: int | None = None,
        duplicate_of: str | None = None,
        ignored_fields: list[str] | None = None,
        ignored_fields_count: int | None = None,
        was_adapted: bool = False,
        dropped_empty_turns: int = 0,
        consent_status_unknown: bool = False,
    ) -> EvaluationResult:
        """Create an isolated EvaluationResult copy without generic copy.deepcopy overhead."""
        updates: dict[str, object] = {
            "violations": [v.model_copy() for v in source.violations] if source.violations else [],
            "ignored_fields": list(ignored_fields if ignored_fields is not None else source.ignored_fields),
        }
        if ignored_fields_count is not None:
            updates["ignored_fields_count"] = ignored_fields_count
        if rec_idx is not None:
            updates["record_index"] = rec_idx
        if duplicate_of is not None:
            updates["duplicate_of"] = duplicate_of
        cloned = source.model_copy(update=updates)
        cloned._was_adapted = was_adapted
        cloned._dropped_empty_turns = dropped_empty_turns
        cloned._consent_status_unknown = consent_status_unknown
        return cloned

    def _duplicate_result(
        self,
        cached: EvaluationResult,
        rec_idx: int,
        ignored_fields: list[str],
        ignored_fields_count: int,
        was_adapted: bool,
        dropped_empty_turns: int,
        consent_status_unknown: bool,
    ) -> EvaluationResult:
        return self._clone_result(
            cached,
            rec_idx=rec_idx,
            duplicate_of=cached.call_id,
            ignored_fields=ignored_fields,
            ignored_fields_count=ignored_fields_count,
            was_adapted=was_adapted,
            dropped_empty_turns=dropped_empty_turns,
            consent_status_unknown=consent_status_unknown,
        )

    def _conflict_result(
        self,
        call: Conversation,
        rec_idx: int,
        chash: str,
        orig_hash: str,
        started: float,
        violations: list[Violation],
    ) -> EvaluationResult:
        res = EvaluationResult(
            record_index=rec_idx,
            call_id=safe_id(call.call_id),
            call_id_ref=call_id_ref(call.call_id),
            status="conflict",
            content_hash=chash,
            policy_version=POLICY_VERSION,
            violations=violations,
            duration_ms=(time.perf_counter() - started) * 1000,
            conflicting_hash=chash,
            original_hash=orig_hash,
            ignored_fields=list(call.ignored_fields),
            ignored_fields_count=call.ignored_fields_count,
        )
        res._was_adapted = call._was_adapted
        res._dropped_empty_turns = call._dropped_empty_turns
        res._consent_status_unknown = call._consent_status_unknown
        return res

    async def evaluate(self, call: Conversation, record_index: int | None = None) -> EvaluationResult:
        rec_idx = (
            record_index
            if record_index is not None
            else (call._record_index if call._record_index is not None else 1)
        )
        started = time.perf_counter()
        masked_id = safe_id(call.call_id)
        id_ref = call_id_ref(call.call_id)

        if _has_mixed_timestamp_awareness(call):
            res = EvaluationResult(
                record_index=rec_idx,
                call_id=masked_id,
                call_id_ref=id_ref,
                status="invalid",
                content_hash=None,
                policy_version=POLICY_VERSION,
                violations=[],
                duration_ms=(time.perf_counter() - started) * 1000,
                error="Mixed naive and timezone-aware timestamps are not allowed.",
                ignored_fields=list(call.ignored_fields),
                ignored_fields_count=call.ignored_fields_count,
            )
            res._was_adapted = call._was_adapted
            res._dropped_empty_turns = call._dropped_empty_turns
            res._consent_status_unknown = call._consent_status_unknown
            return res

        try:
            chash = content_hash(call)
        except Exception as exc:
            err_type = type(exc).__name__
            logger.error(
                "Hashing failed for call_id=%s call_id_ref=%s record_index=%s error_type=%s",
                masked_id,
                id_ref,
                rec_idx,
                err_type,
            )
            res = EvaluationResult(
                record_index=rec_idx,
                call_id=masked_id,
                call_id_ref=id_ref,
                status="error",
                content_hash=None,
                policy_version=POLICY_VERSION,
                violations=[],
                duration_ms=(time.perf_counter() - started) * 1000,
                error_type=err_type,
                ignored_fields=list(call.ignored_fields),
                ignored_fields_count=call.ignored_fields_count,
            )
            res._was_adapted = call._was_adapted
            res._dropped_empty_turns = call._dropped_empty_turns
            res._consent_status_unknown = call._consent_status_unknown
            return res

        async with self._lock:
            existing = self._seen.get(call.call_id)
            if existing is not None:
                orig_hash, cached = existing
                if orig_hash == chash:
                    return self._duplicate_result(
                        cached,
                        rec_idx,
                        call.ignored_fields,
                        call.ignored_fields_count,
                        call._was_adapted,
                        call._dropped_empty_turns,
                        call._consent_status_unknown,
                    )

        try:
            if self._temporal_config is DEFAULT_CONFIG:
                violations = evaluate_policies(call)
            else:
                violations = evaluate_policies(call, config=self._temporal_config)
        except Exception as exc:
            err_type = type(exc).__name__
            err_rule = getattr(exc, "rule_id", None)
            logger.error(
                "Evaluation failed for call_id=%s call_id_ref=%s record_index=%s error_type=%s rule_id=%s",
                masked_id,
                id_ref,
                rec_idx,
                err_type,
                err_rule,
            )
            res = EvaluationResult(
                record_index=rec_idx,
                call_id=masked_id,
                call_id_ref=id_ref,
                status="error",
                content_hash=chash,
                policy_version=POLICY_VERSION,
                violations=[],
                duration_ms=(time.perf_counter() - started) * 1000,
                error_type=err_type,
                rule_id=err_rule if isinstance(err_rule, str) else None,
                ignored_fields=list(call.ignored_fields),
                ignored_fields_count=call.ignored_fields_count,
            )
            res._was_adapted = call._was_adapted
            res._dropped_empty_turns = call._dropped_empty_turns
            res._consent_status_unknown = call._consent_status_unknown
            return res

        status = status_for(violations)
        result = EvaluationResult(
            record_index=rec_idx,
            call_id=masked_id,
            call_id_ref=id_ref,
            status=status,
            content_hash=chash,
            policy_version=POLICY_VERSION,
            violations=violations,
            duration_ms=(time.perf_counter() - started) * 1000,
            ignored_fields=list(call.ignored_fields),
            ignored_fields_count=call.ignored_fields_count,
        )
        result._was_adapted = call._was_adapted
        result._dropped_empty_turns = call._dropped_empty_turns
        result._consent_status_unknown = call._consent_status_unknown
        async with self._lock:
            existing = self._seen.get(call.call_id)
            if existing is not None:
                orig_hash, cached = existing
                if orig_hash == chash:
                    return self._duplicate_result(
                        cached,
                        rec_idx,
                        call.ignored_fields,
                        call.ignored_fields_count,
                        call._was_adapted,
                        call._dropped_empty_turns,
                        call._consent_status_unknown,
                    )
                return self._conflict_result(call, rec_idx, chash, orig_hash, started, violations)
            # Store an isolated snapshot so caller mutations cannot corrupt the cache.
            self._seen[call.call_id] = (
                chash,
                self._clone_result(
                    result,
                    was_adapted=result._was_adapted,
                    dropped_empty_turns=result._dropped_empty_turns,
                    consent_status_unknown=result._consent_status_unknown,
                ),
            )
            return result

    async def evaluate_batch(
        self, calls: Iterable[Conversation | EvaluationResult], concurrency: int = 64
    ) -> list[EvaluationResult]:
        if concurrency < 1:
            raise ValueError("concurrency must be >= 1")
        semaphore = asyncio.Semaphore(concurrency)

        async def bounded(idx: int, item: Conversation | EvaluationResult) -> EvaluationResult:
            if isinstance(item, EvaluationResult):
                return item
            rec_idx = item._record_index if item._record_index is not None else idx
            async with semaphore:
                return await self.evaluate(item, record_index=rec_idx)

        return await asyncio.gather(*(bounded(idx, item) for idx, item in enumerate(calls, 1)))

    @property
    def unique_calls_evaluated(self) -> int:
        return len(self._seen)
