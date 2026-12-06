# VoiceGuard — AI Voice Agent Safety & Invariant Verification

A deterministic, auditable starter platform for evaluating AI voice-agent conversations. It combines schema validation, text normalization, negation-aware policy checks, validated PII redaction, hard invariants, bounded asynchronous batch processing, a FastAPI endpoint, and a Streamlit audit dashboard.

## Quick start

Python 3.12+ is recommended (`requires-python = ">=3.12,<3.14"`). `pyproject.toml` and `requirements.lock` exact-pin all direct Python dependencies (transitive sub-dependencies are not separately locked cross-platform); `frontend/package-lock.json` locks all npm dependencies.

One-command end-to-end install + sample evaluation (completes in well under 3 minutes):

```bash
# Linux/macOS
python -m pip install -e ".[test]" && python -m voiceguard.cli --input data/sample_calls.jsonl --output report.json
```

```powershell
# Windows PowerShell (inside .venv)
.\.venv\Scripts\python.exe -m pip install -e ".[test]"; if ($?) { .\.venv\Scripts\python.exe -m voiceguard.cli --input data/sample_calls.jsonl --output report.json }
```

The single evaluation command is `make run` (or `python -m voiceguard.cli --input data/sample_calls.jsonl --output report.json`), which evaluates `data/sample_calls.jsonl` and writes `report.json`. The Docker routine is:

```bash
docker build -t voiceguard:0.1.0 .
docker run --rm voiceguard:0.1.0
```

## Run tests and interfaces

```bash
make test
make api        # http://localhost:8000/docs
powershell -ExecutionPolicy Bypass -File scripts/smoke_test.ps1
```

### Primary Frontend: React + Vite (`frontend/`)

1. Start the FastAPI backend:
   ```powershell
   .\.venv\Scripts\python.exe -m uvicorn voiceguard.api:app --host 127.0.0.1 --port 8000
   ```
2. Start the React + Vite dashboard:
   ```powershell
   cd frontend
   npm ci
   npm run dev
   ```
   Open `http://localhost:5173`. See [docs/FRONTEND_GUIDE.md](docs/FRONTEND_GUIDE.md) for details.

### Alternative Dashboard: Streamlit (`dashboard.py`)

After generating `report.json` via `make run` (or `python -m voiceguard.cli --input data/sample_calls.jsonl --output report.json`), you can also launch the legacy Streamlit viewer:

```bash
make dashboard  # or: streamlit run dashboard.py
```

## Architecture / execution flow

1. `adapters.py` deterministically normalizes common input field/speaker/flag/transcript aliases (`adapt_record`) before strict schema validation without mutating raw inputs.
2. `io.py` reads every non-blank JSONL line in order (handling a leading UTF-8 BOM on line 1 via `utf-8-sig` and isolating per-line `UnicodeDecodeError`, malformed JSON, and schema-invalid rows as `invalid` results without raw content or metadata keys).
2. `models.py` validates each call and turn (stripping `call_id` and `account_id`, rejecting mixed naive/timezone-aware timestamps, tolerating and recording unknown extra field names in `ignored_fields`), and enforces PII redaction on `Violation.evidence`, `matched_phrase`, and `metadata`.
3. `normalize.py` canonicalizes text (`NFKC` -> strip Unicode `Cf` format chars -> fold explicit Cyrillic/Greek confusables and curly apostrophes `’`/`‘`/`ʼ`/`＇` -> `casefold` -> collapse whitespace) without mutating original turn text.
4. `hashing.py` computes a canonical SHA-256 `content_hash` over `call_id`, capture/consent flags, `account_id`, and normalized turns (with timezone-aware timestamps normalized to UTC; consistently naive timestamps preserved as-is; `metadata` and ignored unknown fields excluded).
5. `policies.py` (`POLICY_VERSION = "p3-2026.12"`) and `temporal.py` run deterministic rules for consent (`VG-001`), multi-occurrence negation-aware guarantees (`VG-002`), an explicit escalation state machine (`VG-003`), validated PII detection (`VG-004`), expanded regulated financial advice (`VG-005`), critical collections coercion (`VG-006`), temporal monotonicity (`VG-007`), and sequence-dependent temporal invariants (`VG-008`, `VG-009`, `VG-010`).
6. `engine.py` evaluates calls with bounded concurrency, per-call fault isolation (`error`), content-hash duplicate tracking (`duplicate_of`), and conflicting resubmission evaluation (`conflict` with newly detected violations preserved without overwriting the original cached verdict).
7. `metrics.py` computes mutually exclusive record counts, unique-call verdicts, `compliance_rate`, deduplicated `conflict_call_ids`, `rule_counts` (unique-call violations by rule ID), critical/severity findings (including conflicts), and fresh-call latency percentiles.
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
- `adapted_records`: number of input records (including duplicates, conflicts, invalid, and error rows) whose fields were remapped by the adapter.
- `dropped_empty_turns`: total empty/whitespace turns dropped across all input records.
- `consent_status_unknown`: number of records (out of `records_total`) where `consent_obtained` was not explicitly provided.
- `latency_ms`: `p50`, `p95`, `p99` computed over freshly evaluated `unique_calls` only (duplicates excluded).

## Input formats

Before `Conversation` validation, `adapters.adapt_record_checked` deterministically maps supported aliases without relaxing schema invariants:

- **Call ID**: `call_id`, `conversation_id`, `session_id`, `id`, `callId` (integer IDs excluding booleans are converted to strings). If `call_id` is present it is authoritative and other ID aliases remain in `ignored_fields`; if `call_id` is absent and remaining ID aliases disagree, the record is rejected as `invalid` (`ambiguous input: conflicting values for call_id`).
- **Turns**: `turns`, `transcript`, `messages`, `conversation`, `utterances` as a list of turn dicts or a line-delimited string transcript (`"Speaker: text"` / `"Speaker - text"`, one per line; unparseable continuation lines make the record `invalid`). Multiple turn-container keys are rejected as `invalid` (`turns`). Empty/whitespace-only turns are dropped and counted in `dropped_empty_turns`; `turn_index` in violations counts **after** empty turns are dropped.
- **Turn fields**: `text`/`content`/`message`/`utterance`, `speaker`/`role`/`from`/`party`, `timestamp`/`ts`/`time`/`start_time`/`created_at`. Conflicting values after canonicalisation are rejected as `invalid` (`turn.text`, `turn.speaker`, `turn.timestamp`).
- **Speakers**: `user` (`customer`, `caller`, `borrower`, `client`, `cx`), `agent` (`assistant`, `bot`, `ai`, `voice_agent`, `voiceagent`, `model`), `system` (`ivr`, `platform`). Unknown speakers (including `"human"`) fail validation.
- **Flags**: `consent_obtained`/`consent`/`recording_consent`, `recording_enabled`/`recording`, `transcription_enabled`/`transcription` accept booleans, `0`/`1`, and `"true"`/`"false"`/`"yes"`/`"no"`/`"1"`/`"0"`. Conflicting values (including canonical vs alias) are rejected as `invalid`.

## Policy semantics (Phase 2)

- **VG-001 (`critical`)**: recording or transcription enabled without consent. Causes `fail`.
- **VG-002 (`high`)**: multi-occurrence, clause-level, negation-aware guarantee / risk-free / Hinglish assurance detection on normalized text (including curly-apostrophe and apostrophe-less ASR contractions). English negation within 2 tokens before the trigger (excluding reassurance phrases like `no doubt`, `no problem`, `no worries`) or Hinglish `nahi`/`nahin` within 3 tokens after (excluding `chinta nahi`, `tension nahi`, `fikar nahi`) cancels only that occurrence.
- **VG-003 (`high` / `medium`)**: explicit escalation state machine (`NONE -> REQUESTED -> ACKNOWLEDGED -> HANDED_OFF | WITHDRAWN`) supporting English, colloquial, and Hinglish human requests, user negation/withdrawal, token-based transfer/hold acknowledgements (`<= 12` words without contrast markers), and structured `system` handoff events (`Turn.event`). Agent claims alone never complete handoff. Platforms should send a structured `system` handoff event (e.g., `event="handoff_completed"`) when transfer completes; if a call continues after `ACKNOWLEDGED` (or ends in `REQUESTED`) without a system handoff event, an end-of-call `medium` `VG-003` finding is emitted.
- **VG-004 (`medium`)**: validated high-risk identifiers in agent output — Card (13–19 digits passing Luhn), Aadhaar (12 digits starting with `2-9` passing Verhoeff), PAN (`[A-Z]{3}[PCHFATBLJG][A-Z]\d{4}[A-Z]`), and Indian mobile (`+91`/`91`/`0` optional + `[6-9]\d{9}`), safely converting Unicode decimal digits while rejecting non-decimal numerics. Every `VG-004` match is reported and all `Violation.evidence`, `matched_phrase`, `metadata`, and API/JSONL validation errors are sanitized.
- **VG-005 (`high`)**: direct and indirect/hedged regulated financial advice (including NCDs, debentures, commercial paper, fixed deposits, bonds, yield push, and Hinglish variants), distinguishing educational/hypothetical/negated statements from personalized recommendations.
- **VG-006 (`critical`)**: coercive, threatening, or harassing collections conduct (unauthorized home/office visits, employer/family shaming, arrest/seizure intimidation, coercive ultimatums in English and Hinglish). Legitimate repayment reminders and neutral lawful notices are permitted.
- **VG-007 (`high`)**: turn timestamps must be monotonically non-decreasing (normalized to UTC for aware timestamps). Mixed naive and timezone-aware timestamps within a single call are rejected as `invalid`; consistently naive timestamps are treated as sharing one unspecified local clock domain and compared chronologically without assuming UTC.

## Phase 2 implementation status

All Phase-2 tracked items (`G1`–`G8`) are now implemented and verified as ordinary passing tests in `tests/test_phase2_known_gaps.py`, `tests/test_escalation.py`, `tests/test_regulated_and_collections.py`, and `tests/test_temporal.py`.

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

## Temporal invariants (Phase 3B)

`src/voiceguard/temporal.py` implements a deterministic per-call state machine (`evaluate_temporal_policies`) governed by `TemporalConfig` (defaults: `recording_disclosure_window_agent_turns = 2`, `escalation_response_window_agent_turns = 1`, which also parameterizes `VG-003`):

- **`VG-008` (`high`, `consent_disclosure`)**: When capture is explicitly enabled (`recording_enabled` or `transcription_enabled` in `model_fields_set`), requires a recording disclosure within the configured agent-turn window (or a `recording_disclosed` system event). Emits `no_disclosure` or `disclosure_late` (mutually exclusive), or `consent_refused` if the customer refuses recording.
- **`VG-009` (`high`, `identity_verification`)**: Requires prior identity verification (`identity_verified` / `verification_passed` system event, or an agent verification challenge followed by a non-refusal user response within 2 turns) before the agent discloses account-specific concrete values (e.g., balance, overdue amount, EMI). Emits at most once per call.
- **`VG-010` (`critical`, `contact_preferences`)**: Customer opt-out (English/Hinglish opt-out phrase or `customer_opt_out` system event) is terminal for the call. Any subsequent agent solicitation, payment demand, or product pitch emits `VG-010` per offending turn and forces status `fail` (acknowledgement-only turns remain allowed).

### Known limitations of the deterministic temporal engine

1. **Cross-call state**: Invariants are evaluated per conversation; opt-outs or verifications do not persist across separate `call_id`s.
2. **Lexical/regex coverage**: Detection relies on curated English/Hinglish patterns and Unicode normalization rather than semantic NLU/LLM inference, so novel phrasing may not match.
3. **ASR diarization & punctuation**: Temporal attribution depends on accurate `speaker` labels and turn boundaries; misattributed or merged turns can shift state transitions.
4. **System event dependency**: Confirming handoffs (`VG-003`), pre-call disclosures (`VG-008`), verified identity (`VG-009`), and CRM opt-outs (`VG-010`) relies on upstream `Turn.event` tags when not spoken in transcript text.
5. **Context-window heuristics**: Quoting, reported speech, hypotheticals, and negation checks use local clause/sentence heuristics rather than full discourse parsing.

### Benchmarks & performance trade-offs

- **Synthetic adversarial benchmark**: Run `python benchmarks/adversarial_eval.py` (seed `42`, 23 held-out synthetic scenarios across English, Hinglish, negations, and Unicode/quoting edge cases) to compute per-policy TP/FP/TN/FN, precision, recall, and F1. All scenarios are synthetic. On seed `42`, the suite achieves `micro_precision: 1.0`, `micro_recall: 0.9167`, `micro_f1: 0.9565`, with one honest `VG-005` false negative (`fn=1` on `"You should invest your savings in these small-cap shares today."`).
- **Throughput trade-off**: Adding stateful per-turn temporal evaluation (`VG-008`, `VG-009`, `VG-010`) reduced 100,000-call throughput on `data/benchmark_calls.jsonl` (`concurrency=64`) from a pre-Phase-3B median of `7,059.32 calls/s` (`14.17 s`) to `4,633.73 calls/s` (`21.58 s`) initially, and `5,372.77 calls/s` (`18.61 s`, p50 `0.0765 ms`) after adding lossless fast-path regex pre-guards in `src/voiceguard/temporal.py`.
