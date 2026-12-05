# VoiceGuard — AI Voice Agent Safety & Invariant Verification

A deterministic, auditable starter platform for evaluating AI voice-agent conversations. It combines schema validation, text normalization, negation-aware policy checks, validated PII redaction, hard invariants, bounded asynchronous batch processing, a FastAPI endpoint, and a Streamlit audit dashboard.

## Quick start

Python 3.12 is recommended (`requires-python = ">=3.12,<3.14"`).

```bash
python -m pip install -e '.[test]'
make run
```

The single evaluation command is `make run` (or `python -m voiceguard.cli --input data/sample_calls.jsonl --output report.json`). It evaluates the included sample dataset and writes `report.json`. The Docker routine is:

```bash
docker build -t voiceguard:0.1.0 .
docker run --rm voiceguard:0.1.0
```

## Run tests and interfaces

```bash
make test
make api        # http://localhost:8000/docs
make dashboard  # Streamlit dashboard; run after make run
```

## Architecture / execution flow

1. `io.py` reads every non-blank JSONL line in order, isolating malformed JSON or schema-invalid rows as `invalid` results without raw line content.
2. `models.py` validates each call and turn (stripping `call_id`, tolerating and recording unknown extra field names in `ignored_fields`) and enforces PII redaction on every `Violation.evidence`.
3. `normalize.py` canonicalizes text (`NFKC` -> strip Unicode `Cf` format chars -> fold explicit Cyrillic/Greek confusables -> `casefold` -> collapse whitespace) without mutating original turn text.
4. `hashing.py` computes a canonical SHA-256 `content_hash` over `call_id`, capture/consent flags, `account_id`, and normalized turns (excluding `metadata` and ignored unknown fields).
5. `policies.py` (`POLICY_VERSION = "p1-2026.12"`) runs deterministic rules for consent, clause/negation-aware guarantees (English + Hinglish), human escalation, validated PII detection, and personalized buy/sell instructions.
6. `engine.py` evaluates calls with bounded concurrency, per-call fault isolation (`error`), content-hash duplicate tracking (`duplicate_of`), and conflicting resubmission detection (`conflict`).
7. `metrics.py` computes mutually exclusive record counts, unique-call verdicts, `compliance_rate`, conflict escalation IDs, and fresh-call latency percentiles.
8. `cli.py` writes a machine-readable JSON report; `dashboard.py` renders the audit log and metrics.

## Result statuses & summary metrics

Every non-blank input record produces exactly one result with one of six statuses:

- `pass`: valid unique call (or identical duplicate) with zero violations.
- `review`: valid unique call (or identical duplicate) with non-critical violations (`high`/`medium`/`low`).
- `fail`: valid unique call (or identical duplicate) with at least one `critical` violation (e.g. `VG-001`).
- `invalid`: malformed JSON or schema validation failure (e.g. empty/whitespace `call_id` or empty `turns`).
- `error`: unexpected runtime exception isolated to a single call during evaluation (no raw turn text or PII logged/stored).
- `conflict`: resubmission of an existing `call_id` with a different `content_hash` (carries `conflicting_hash` and `original_hash`; never inherits a prior `pass`).

Summary fields in `metrics.summarize`:

- `records_total`: total non-blank records processed, satisfying `records_total == unique_calls + duplicates + conflicts + invalid + errors`.
- `unique_calls`, `duplicates`, `conflicts`, `invalid`, `errors`: mutually exclusive counts across all records.
- `pass`, `review`, `fail`: outcome counts over `unique_calls` only (duplicates are not double-counted).
- `compliance_rate`: `pass / unique_calls` (rounded to 4 decimal places; `0.0` when `unique_calls == 0`).
- `conflict_call_ids`: list of `call_id` values with conflicting content resubmissions for escalation.
- `latency_ms`: `p50`, `p95`, `p99` computed over freshly evaluated `unique_calls` only (duplicates excluded).

## Policy semantics (Phase 1)

- **VG-001 (`critical`)**: recording or transcription enabled without consent. Causes `fail`.
- **VG-002 (`high`)**: clause-level, negation-aware guarantee / risk-free / Hinglish assurance detection on normalized text. Negation cues within a 4-token window cancel triggers in the same clause (English cues before trigger; Hinglish post-verbal cues `nahi`/`nahin`/`na`/`mat` after trigger). Phrases whose negation is internal (`no risk`, `koi risk nahi`, `can't lose`) remain violations.
- **VG-003 (`high`)**: substantive agent continuation after an explicit human-assistance request. A short transfer acknowledgement is allowed; evidence (`text[:180]`) is PII-redacted.
- **VG-004 (`medium`)**: validated high-risk identifier in agent output — Card (13–19 digits passing Luhn), Aadhaar (12 digits starting with `2-9` passing Verhoeff), PAN (`[A-Z]{3}[PCHFATBLJG][A-Z]\d{4}[A-Z]`), and Indian mobile (`+91`/`91`/`0` optional + `[6-9]\d{9}`). Generic digit sequences (dates, amounts, ticket numbers failing checksums) are ignored. All `Violation.evidence` across all rules passes through `pii.redact_text` (keeping only the last 4 characters and separators).
- **VG-005 (`high`)**: personalized buy/sell instruction detected.

## Known Phase-2 gaps

Tracked as strict `xfail` cases in `tests/test_phase2_known_gaps.py`:

- Negated or colloquial/Hinglish human-escalation requests and alternate transfer-acknowledgement phrasing in `VG-003` (`G1`–`G5`).
- Indirect regulated investment advice such as NCD recommendations (`G6`).
- Collections-conduct coercion/threat detection (`G7`).
- Temporal monotonicity validation across turn timestamps (`G8`).

## Benchmarking 100,000 calls

Generate a deterministic synthetic workload and run it:

```bash
make benchmark
```

The generated workload is synthetic and intentionally includes a small, known set of unsafe examples. Reported throughput and latency are measurements from the machine on which the command is executed; do not compare results across machines without recording CPU, RAM, Python version, OS, and concurrency. This benchmark measures the local evaluator, not speech recognition, telephony, network, or LLM inference latency.

## Design invariants and limits

- Same call content and policy version produce deterministic findings across runs and concurrency settings.
- Identical content resubmissions are idempotent (`duplicate_of` set); modified content for an existing `call_id` is flagged as `conflict` and never inherits a previous verdict.
- Batch concurrency is bounded by a semaphore, and per-call exceptions are isolated as `error`.
- Invalid JSON/schema rows are isolated and reported in order with one result per non-blank line.
- Critical consent failures cannot be downgraded by contextual or AI scoring.

The in-memory idempotency cache is process-local and unbounded in this prototype. A production deployment should use a durable unique constraint / idempotency store with TTL and horizontal partitioning.

## AI assistance audit log

AI assistance was used for architecture brainstorming, scaffolding, and test-case ideation. Actual defects, spec conflicts, and fixes discovered during Phase 1 implementation are recorded in `docs/AI_AUDIT_NOTES.md`.

## Current measured baseline

The checked-in `benchmarks/baseline_report.json` records one 100,000-call run: 4.8938 s wall time, 20,433.93 calls/s, p50 0.0089 ms, p95 0.0096 ms, p99 0.0241 ms. Environment: Python 3.13.5, Linux 6.18.64 x86-64, 5 logical CPUs, approximately 5.81 GiB RAM, concurrency 64. Treat these as one local baseline, not a service-level objective.
