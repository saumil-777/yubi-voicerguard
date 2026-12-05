from __future__ import annotations
from collections import Counter
from .models import EvaluationResult

def summarize(results: list[EvaluationResult]) -> dict:
    statuses = Counter(r.status for r in results)
    severities = Counter(v.severity for r in results for v in r.violations)
    latencies = sorted(r.duration_ms for r in results)
    def percentile(p: float) -> float:
        if not latencies: return 0.0
        return latencies[min(len(latencies)-1, int((len(latencies)-1)*p))]
    total = len(results)
    return {
        "total_calls": total,
        "pass": statuses["pass"], "review": statuses["review"], "fail": statuses["fail"],
        "violation_count": sum(severities.values()), "severity_counts": dict(severities),
        "compliance_rate": round(statuses["pass"] / total, 4) if total else 0.0,
        "latency_ms": {"p50": round(percentile(.50), 4), "p95": round(percentile(.95), 4), "p99": round(percentile(.99), 4)},
    }
