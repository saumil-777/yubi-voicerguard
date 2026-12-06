from __future__ import annotations

from collections import Counter

from .models import EvaluationResult
from .pii import safe_id


def summarize(results: list[EvaluationResult]) -> dict:
    records_total = len(results)
    unique_calls = 0
    duplicates = 0
    conflicts = 0
    invalid = 0
    errors = 0
    conflict_call_ids: list[str] = []
    seen_conflict_keys: set[tuple[str | None, str | None]] = set()
    adapted_records = 0
    dropped_empty_turns = 0
    consent_status_unknown = 0

    unique_statuses: Counter[str] = Counter()
    severities: Counter[str] = Counter()
    conflict_severities: Counter[str] = Counter()
    rule_counts: Counter[str] = Counter()
    fresh_latencies: list[float] = []

    for r in results:
        if getattr(r, "_was_adapted", False):
            adapted_records += 1
        dropped_empty_turns += getattr(r, "_dropped_empty_turns", 0)
        if getattr(r, "_consent_status_unknown", False):
            consent_status_unknown += 1
        if r.status == "invalid":
            invalid += 1
        elif r.status == "error":
            errors += 1
        elif r.status == "conflict":
            conflicts += 1
            masked_cid = safe_id(r.call_id)
            dedupe_key = (r.call_id_ref, masked_cid)
            if masked_cid is not None and dedupe_key not in seen_conflict_keys:
                seen_conflict_keys.add(dedupe_key)
                conflict_call_ids.append(masked_cid)
            for v in r.violations:
                severities[v.severity] += 1
                conflict_severities[v.severity] += 1
        elif r.duplicate_of is not None:
            duplicates += 1
        else:
            unique_calls += 1
            unique_statuses[r.status] += 1
            fresh_latencies.append(r.duration_ms)
            for v in r.violations:
                severities[v.severity] += 1
                rule_counts[v.rule_id] += 1

    latencies = sorted(fresh_latencies)

    def percentile(p: float) -> float:
        if not latencies:
            return 0.0
        return latencies[min(len(latencies) - 1, int((len(latencies) - 1) * p))]

    pass_count = unique_statuses["pass"]
    return {
        "records_total": records_total,
        "total_calls": records_total,
        "unique_calls": unique_calls,
        "duplicates": duplicates,
        "conflicts": conflicts,
        "invalid": invalid,
        "invalid_records": invalid,
        "errors": errors,
        "pass": pass_count,
        "review": unique_statuses["review"],
        "fail": unique_statuses["fail"],
        "violation_count": sum(severities.values()),
        "severity_counts": dict(severities),
        "rule_counts": dict(rule_counts),
        "critical_findings": severities.get("critical", 0),
        "conflict_violation_count": sum(conflict_severities.values()),
        "conflict_severity_counts": dict(conflict_severities),
        "compliance_rate": round(pass_count / unique_calls, 4) if unique_calls else 0.0,
        "conflict_call_ids": conflict_call_ids,
        "adapted_records": adapted_records,
        "dropped_empty_turns": dropped_empty_turns,
        "consent_status_unknown": consent_status_unknown,
        "latency_ms": {
            "p50": round(percentile(0.50), 4),
            "p95": round(percentile(0.95), 4),
            "p99": round(percentile(0.99), 4),
        },
    }
