# VoiceGuard — AI Voice Agent Safety & Invariant Verification

A deterministic, auditable starter platform for evaluating AI voice-agent conversations. It combines schema validation, policy checks, hard invariants, bounded asynchronous batch processing, a FastAPI endpoint, and a Streamlit audit dashboard.

## Quick start

Python 3.12 is recommended.

```bash
python -m pip install -e '.[test]'
make run
```

The single evaluation command is `make run`. It evaluates the included sample dataset and writes `report.json`. The Docker routine is:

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

1. `io.py` reads JSONL records and isolates malformed rows rather than aborting the batch.
2. `models.py` validates each call and turn with strict Pydantic schemas.
3. `policies.py` runs deterministic rules for consent, absolute guarantees, human escalation, sensitive-identifier patterns, and personalized buy/sell instructions.
4. `engine.py` evaluates calls with bounded concurrency and call-ID idempotency.
5. `metrics.py` computes status counts, violation counts, compliance rate, and latency percentiles.
6. `cli.py` writes a machine-readable JSON report; `dashboard.py` renders the audit log and metrics.

## Policy semantics

- VG-001 (critical): recording or transcription enabled without consent. This causes `fail`.
- VG-002 (high): absolute guarantee / risk-free language. This causes `review`.
- VG-003 (high): substantive agent continuation after an explicit human-assistance request. A transfer acknowledgement is allowed.
- VG-004 (medium): output resembles a sensitive identifier. This is a review finding, not proof of disclosure.
- VG-005 (high): personalized buy/sell instruction detected.

These are illustrative starter policies, not a substitute for legal/compliance approval. Production deployment requires policy-owner sign-off, jurisdiction-specific rules, secure storage, access control, retention controls, and human adjudication of ambiguous findings.

## Benchmarking 100,000 calls

Generate a deterministic synthetic workload and run it:

```bash
make benchmark
```

The generated workload is synthetic and intentionally includes a small, known set of unsafe examples. Reported throughput and latency are measurements from the machine on which the command is executed; do not compare results across machines without recording CPU, RAM, Python version, OS, and concurrency. This benchmark measures the local evaluator, not speech recognition, telephony, network, or LLM inference latency.

## Design invariants and limits

- Same call content and policy version produce deterministic findings.
- Repeated call IDs are idempotent within one process lifetime; the first result wins.
- Batch concurrency is bounded by a semaphore.
- Invalid JSON/schema rows are isolated and reported.
- Critical consent failures cannot be downgraded by contextual or AI scoring.

The in-memory idempotency cache is process-local and unbounded in this prototype. A production deployment should use a durable unique constraint / idempotency store with TTL and horizontal partitioning. The starter rules use regex heuristics; semantic false positives/negatives are expected and should be measured against a labeled evaluation set.

## AI assistance audit log

AI assistance was used for architecture brainstorming, scaffolding, and test-case ideation. All generated logic must be reviewed and tested by the candidate. A known design hazard addressed in this implementation: a broad phone-number regex can flag ordinary numeric sequences. Therefore VG-004 is classified as a medium-severity review finding and must not be treated as a confirmed privacy breach. The candidate should retain the actual prompts, tool names, generated suggestions, and any additional defects discovered during implementation in the final audit log. Do not claim tools or debugging incidents that did not occur.

## Current measured baseline

The checked-in `benchmarks/baseline_report.json` records one 100,000-call run: 4.8938 s wall time, 20,433.93 calls/s, p50 0.0089 ms, p95 0.0096 ms, p99 0.0241 ms. Environment: Python 3.13.5, Linux 6.18.64 x86-64, 5 logical CPUs, approximately 5.81 GiB RAM, concurrency 64. Treat these as one local baseline, not a service-level objective.
