# Problem 4 — AI Voice Agent Safety & Invariant Verification

**Candidate Name:** Saumil Singhal  
**Institution & Roll Identifier:** VIT Bhopal | [Enter College Roll Number]  
**GitHub Repository Link:** [Repository URL]  
**Target Commit Hash:** Exact frozen SHA supplied separately to the campus coordinator (see submission message).

## 1. Problem Definition

VoiceGuard audits AI voice-agent conversations for policy violations and safety failures. The target is a scalable validation framework for a simulated 100,000 calls/day workload, with explainable findings and hard safety boundaries that cannot be overridden by probabilistic scoring.

## 2. Solution Approach with Use Case

1. Ingest normalized conversation records through JSONL or an API.
2. Validate call metadata and ordered turns.
3. Evaluate deterministic policies for consent, guarantees, human escalation, sensitive identifiers, and personalized investment instructions.
4. Assign pass/review/fail status and retain rule-level evidence.
5. Export JSON reports and inspect findings in a dashboard.

Deterministic rules were chosen for critical controls because they are reproducible and auditable. Regex-based checks are fast but can produce false positives; ambiguous identifier findings are therefore sent for review rather than declared confirmed breaches.

## 3. User Interface Design

The Streamlit dashboard displays evaluated-call totals, pass/review/fail counts, latency metrics, and a rule-level violation audit table. The API also exposes `/health` and `/evaluate` endpoints.

## 4. System Architecture & Technical Approach

The system is separated into schema models, policy evaluation, orchestration, metrics, I/O, API, and dashboard modules. Pydantic validates inputs; compiled regular expressions perform deterministic text checks; asyncio with a semaphore bounds batch concurrency; a call-ID cache provides process-local idempotency. The engine is independent of the UI and can be invoked through CLI or API.

## 5. Invariants, Concurrency & Edge Conditions

- Recording/transcription cannot be enabled without consent; this is a critical failure.
- Repeated call IDs return the first computed result within a process.
- Batch concurrency is bounded and invalid concurrency is rejected.
- Malformed input rows do not abort valid records in the same JSONL batch.
- Only a short, transfer-focused acknowledgement (15 words or fewer) is allowed after a human request; substantive continuation is flagged.
- Tests cover consent boundaries, guarantee claims, escalation, identifier patterns, duplicate IDs, batch ordering, and invalid concurrency.

## 6. Empirical Benchmarks & Performance Metrics

A local 100,000-call synthetic run completed in 4.8938 seconds at 20,433.93 calls/second, with measured per-call evaluator latency p50 0.0089 ms, p95 0.0096 ms, and p99 0.0241 ms. Environment: Python 3.13.5, Linux 6.18.64 x86-64, 5 logical CPUs, approximately 5.81 GiB RAM, batch concurrency 64. The workload contains 5,000 guarantee-claim examples and 1,000 no-consent capture examples (some overlap). The synthetic benchmark excludes ASR, telephony, network, and LLM inference latency; it measures the deterministic evaluation core only. Re-run `make benchmark` on the reviewer machine for comparable local measurements.

## 7. Trade-Off Analysis & Scalability Limits

The in-memory cache provides low-latency idempotency but is process-local and unbounded. At 10× scale, durable idempotency should move to a partitioned database or Redis-compatible store with TTL; ingestion should use a durable queue and stateless evaluator workers. Regex rules are fast but less context-aware than model-based evaluation. A hybrid design can add an asynchronous semantic review lane while preserving deterministic enforcement for hard invariants.

## 8. AI Assistance Audit Log

LLM engine used: ChatGPT (GPT-6). No other LLM engine or AI coding utility was used in this build. ChatGPT assisted with architecture brainstorming, code scaffolding, and test-case ideation. During review, an initial escalation check treated any agent response containing words such as “connect” or “human” as a safe transfer acknowledgement. This could have allowed an unsafe response such as “I will connect you with a representative, but you should buy this stock.” The defect was diagnosed by constructing that adversarial test. The check was tightened to permit only a short transfer-focused acknowledgement of at most 15 words, and a regression test was added. Regex-based identifier matches are also treated as review findings because broad patterns can flag benign numeric strings; they are not asserted as confirmed privacy breaches. Candidate must accurately disclose the AI tools actually used during development and review.
