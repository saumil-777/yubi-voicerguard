# Problem 4 — AI Voice Agent Safety & Invariant Verification

**Candidate Name:** Saumil Singhal
**Institution & Roll Identifier:** VIT Bhopal | 23BAI11005
**GitHub Repository Link:** https://github.com/saumil-777/yubi-voicerguard
**Branch:** `phase-3b-temporal-invariants`
**Target Commit Hash:** `be4d4eaf77a9a31cd986f9272a45c8f7236e4ce7` (latest pushed implementation commit; a subsequent documentation commit changes HEAD, so the final frozen SHA is supplied externally after the final commit)

## 1. Problem Definition

VoiceGuard audits AI voice-agent conversations for policy violations and safety failures. The target is a scalable validation framework for a simulated 100,000 calls/day workload, with explainable findings and hard safety boundaries that cannot be overridden by probabilistic scoring.

## 2. Solution Approach with Use Case

1. Ingest normalized conversation records through JSONL or an API.
2. Validate call metadata and ordered turns.
3. Evaluate ten deterministic policies (`VG-001` through `VG-010`) covering consent, guaranteed-return claims, escalation state machine, validated PII detection, regulated financial advice, collections coercion, timestamp monotonicity, recording disclosure/refusal, identity verification before account disclosure, and terminal customer opt-out.
4. Assign pass/review/fail status (`status_for`, where critical findings never downgrade) and retain redacted rule-level evidence.
5. Export JSON reports and inspect findings in the React dashboard.

Deterministic rules were chosen for critical controls because they are reproducible and auditable. Regex-based checks are fast but can produce false positives or miss novel phrasing; ambiguous identifier findings are therefore sent for review rather than declared confirmed breaches.

## 3. User Interface Design

The `frontend/` React + Vite + Tailwind CSS + Recharts + Lucide React application provides five views: Overview Dashboard, Conversation Auditor (JSONL upload & evaluation), Violation Explorer (search and severity/policy/status filters), Policy Explorer (`VG-001`–`VG-010`), and Reports (summary, rule-wise counts, and JSON download). It connects to the FastAPI backend (`/health`, `/policies`, `/evaluate`, `/evaluate-jsonl`).

## 4. System Architecture & Technical Approach

The system is separated into schema models, policy evaluation, orchestration, metrics, I/O, API, and dashboard modules. Pydantic validates inputs; compiled regular expressions perform deterministic text checks; asyncio with a semaphore bounds batch concurrency; a call-ID cache provides process-local idempotency. The engine is independent of the UI and can be invoked through CLI or API.

## 5. Invariants, Concurrency & Edge Conditions

- Recording/transcription cannot be enabled without consent; this is a critical failure.
- Repeated identical call IDs return the cached result (`duplicate_of`), while mismatched content hashes for an existing `call_id` are flagged as `conflict` with newly detected violations preserved.
- Sensitive identifiers (`VG-004`) and raw PII (PAN, Aadhaar, card, phone) are masked in findings, JSON reports, and API responses.
- Batch concurrency is bounded and invalid concurrency is rejected.
- Malformed input rows do not abort valid records in the same JSONL batch.
- Only a short, transfer-focused acknowledgement (15 words or fewer) is allowed after a human request; substantive continuation is flagged.
- Tests cover consent boundaries, guarantee claims, escalation, identifier patterns, duplicate IDs, batch ordering, and invalid concurrency.

## 6. Empirical Benchmarks & Performance Metrics

- **Throughput (100,000 synthetic calls, `concurrency=64`)**: Phase 0 baseline recorded `20,433.93 calls/s` (`4.8938 s`, p50 `0.0089 ms`). After adding Phase 2 normalization/PII hardening and Phase 3B stateful per-turn temporal invariants (`VG-008`–`VG-010`) with lossless regex pre-guards, a 100,000-call local run completed in `18.6124 s` at `5,372.77 calls/s` (p50 `0.0765 ms`, p95 `0.1528 ms`, p99 `0.2933 ms`). Throughput measures evaluator speed only, not detection accuracy, and excludes ASR, telephony, and network latency.
- **Detection accuracy (synthetic adversarial benchmark)**: `python benchmarks/adversarial_eval.py` (seed `42`, 23 held-out synthetic scenarios across English, Hinglish, negations, and Unicode/quoting edge cases) achieved `micro_precision: 1.0`, `micro_recall: 0.9167`, `micro_f1: 0.9565`, with one honest `VG-005` false negative (`fn=1` on `"You should invest your savings in these small-cap shares today."`).

## 7. Trade-Off Analysis & Scalability Limits

The in-memory cache provides low-latency idempotency but is process-local and unbounded. Temporal invariants (`VG-008`–`VG-010`) are evaluated per call and do not persist state across separate `call_id`s; accuracy also depends on upstream `speaker` diarization and `Turn.event` tags. Regex rules are fast and deterministic but less context-aware than model-based evaluation. At 10× scale, durable idempotency should move to a partitioned store with TTL, and an asynchronous semantic review lane can complement deterministic hard invariants.

## 8. AI Assistance Audit Log

AI coding assistants were used during development for architecture scaffolding, test-case ideation, and code review. All verified AI-generated defects caught during independent verification and test runs—including validation `loc` PII leakage, conflict violation omission, negation-window bugs, and the Phase 3B `_CONSENT_REFUSAL_FAST_RE` `"recorded"` omission—are recorded truthfully with diagnoses and regression tests in `docs/AI_AUDIT_NOTES.md`.
