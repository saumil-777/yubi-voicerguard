# AI Audit Notes

This log records actual defects, spec conflicts, and fixes discovered during Phase 1, Phase 1.1, and Phase 2 implementation and independent verification.

---

## Phase 1 & 1.1 Notes

### 1. Existing test conflict with content-hash conflict detection (`test_duplicate_call_id_is_idempotent`)

- **Affected file**: `tests/test_engine.py`
- **What was present**: Baseline `test_duplicate_call_id_is_idempotent` submitted `call("same", consent_obtained=True)` followed by `call("same", consent_obtained=True, recording_enabled=True)` and asserted `first.model_dump() == second.model_dump()`.
- **Diagnosis**: Spec C includes `recording_enabled` in `content_hash`, requiring modified resubmissions to produce `status="conflict"` rather than reusing `"pass"`.
- **Correction**: Escalated to the user and updated `test_duplicate_call_id_is_idempotent` to verify both identical-content duplication (`duplicate_of == "same"`) and modified-content conflict (`status == "conflict"`).

### 2. Step-0.4 baseline reproduction findings (3 cases passed on unmodified code)

- `N2` (`"I will never promise a fixed return."`), `P5` (`"Your outstanding amount is 1,250,000 rupees, due 12 05 2026 at 10 30."`), and `test_user_spoken_pii_not_vg004` already passed on `c2efe7e`. All other Section 4.1 cases failed on baseline.

### 3. Guarantee pattern coverage vs. negation window boundary (`VG-002`)

- Generalized `zero chance` to `r"\bzero\s+chance\b(?:\s+\w+){0,2}\s+\blos(?:e|ing)\b"` and checked negation strictly outside `[match.start(), match.end()]` so embedded negation phrases (`no risk`, `koi risk nahi`, `can't lose`) do not self-cancel.

### 4. Environment note on `make run` (Windows)

- GNU `make` is not installed on the Windows host; verified via `python -m voiceguard.cli --input data/sample_calls.jsonl --output report.json`.

---

## Phase 2 — Independently Discovered AI-Generated Defects (from commit `fe42dd6`)

All six defects below originated in AI-generated Phase 1 / Phase 1.1 code and were surfaced by independent adversarial execution against `fe42dd6`.

### H1 — PII leakage through validation error `loc` paths

- **Affected files**: `src/voiceguard/api.py` (`validation_exception_handler`), `src/voiceguard/io.py` (`_short_validation_error`).
- **Failing input**: `metadata: {"ABCPE1234F": [1]}` (or card/Aadhaar/mobile keys inside `metadata`).
- **Incorrect behavior**: Phase 1.1 sanitized `msg` with `redact_text`, but passed raw `err["loc"]` directly into the HTTP 422 response and JSONL `EvaluationResult.error`, leaking `"ABCPE1234F"` in `report.json` and API responses.
- **Why it was wrong**: Pydantic v2 includes user-controlled dictionary keys in `loc` (`("metadata", "ABCPE1234F")`), and `redact_text` was not applied to `loc` nor were `metadata` keys replaced.
- **Correction**: Added `sanitize_error_loc` in `src/voiceguard/pii.py` to replace every path segment below `"metadata"` with `"<key>"` and redact any remaining segments, applied in both `api.py` and `io.py`.
- **Regression test**: `tests/test_integration.py::test_h1_metadata_keys_with_pii_do_not_leak_in_api_or_jsonl_report`.

### H2 — Conflicting resubmissions discarded policy violations

- **Affected files**: `src/voiceguard/engine.py` (`EvaluationEngine.evaluate`, `_conflict_result`), `src/voiceguard/metrics.py` (`summarize`).
- **Failing input**: Clean call `"k"` with consent, followed by call `"k"` with `consent_obtained=False` and `"This is guaranteed."`.
- **Incorrect behavior**: `EvaluationEngine.evaluate` returned `_conflict_result(..., violations=[])` before calling `evaluate_policies`, hiding `VG-001` and `VG-002` findings and omitting conflict critical findings from summary metrics.
- **Why it was wrong**: Conflict detection short-circuited policy evaluation on hash mismatch instead of auditing the conflicting payload independently.
- **Correction**: Evaluated conflicting payloads via `evaluate_policies`, preserved their violations on the `conflict` result without mutating `self._seen`, and included conflict violations in `severity_counts`, `violation_count`, `critical_findings`, and `conflict_violation_count` in `summarize`.
- **Regression test**: `tests/test_idempotency.py::test_h2_conflict_preserves_violations_and_counts_critical_findings`.

### H3 — Guarantee negation logic suppressed genuine violations and checked only the first match

- **Affected file**: `src/voiceguard/policies.py` (`detect_guarantee_violation`, `_has_negation_in_window`, `_HI_NEGATION_TOKENS`).
- **Failing inputs**: `"Your returns are guaranteed hai na?"`, `"guaranteed return milega chinta mat karo"`, `"main guarantee deta hoon tension mat lo"`, `"No doubt it's guaranteed."`, `"no problem it's guaranteed"`, and `"there is no guarantee in the market and we guarantee your returns"`.
- **Incorrect behavior**: Using `pattern.search` stopped after the negated first occurrence; 4-token pre/post windows and treating `na`, `mat`, `"no doubt"`, `"no problem"`, `"chinta nahi"`, `"tension nahi"` as negations suppressed genuine `VG-002` violations.
- **Why it was wrong**: Broad token-window heuristics treated conversational tags (`hai na`), reassurance phrases (`chinta mat`, `no doubt`), and a negated first mention as global cancellation for the whole clause.
- **Correction**: Switched to `pattern.finditer` over all occurrences, narrowed English negation window to 2 tokens before and Hinglish to 3 tokens after (`nahi`/`nahin` only; removed `na`/`mat`), and excluded English/Hinglish reassurance phrases.
- **Regression test**: `tests/test_negation.py::test_h3_reassurance_and_multi_occurrence_negation_cases`.

### M1 — Curly apostrophes and apostrophe-less ASR contractions mishandled

- **Affected files**: `src/voiceguard/normalize.py` (`CONFUSABLES`), `src/voiceguard/policies.py` (`_EN_NEGATION_TOKENS`, `GUARANTEE_TRIGGERS`).
- **Failing inputs**: `"I can’t guarantee returns."`, `"I cant guarantee returns."`, `"You can’t lose money with this."`, `"You cant lose money with this."`.
- **Incorrect behavior**: `CONFUSABLES` did not map `’`, `‘`, `ʼ`, `＇` to `'`, and `cant`/`dont`/`wont` were not recognized by negation or loss-prevention patterns.
- **Why it was wrong**: Curly apostrophes caused `"can’t"` to split into `["can", "t"]` in `_TOKEN_RE`, breaking both negation cancellation and `can't lose` matching, and ASR transcripts often omit apostrophes entirely.
- **Correction**: Normalized `’`, `‘`, `ʼ`, `＇` to `'` in `CONFUSABLES`, added `cant`/`dont`/`wont` to `_EN_NEGATION_TOKENS`, and updated the loss-prevention trigger regex.
- **Regression tests**: `tests/test_normalize.py::test_normalize_curly_apostrophes_to_ascii`, `tests/test_negation.py::test_m1_curly_apostrophes_and_asr_contractions`.

### M2 — Unicode decimal digits crashed Aadhaar/Luhn validation

- **Affected file**: `src/voiceguard/pii.py` (`is_valid_luhn`, `is_valid_verhoeff`, `_digits_only`, `_normalize_with_spans`, regex flags).
- **Failing input**: Non-ASCII Unicode digits (e.g. Devanagari `२३४५ ६७८९ ०१२४`) or non-decimal digits matched by `\d` without `re.ASCII` when indexed via `ord(ch) - 48`.
- **Incorrect behavior**: `\d` without `re.ASCII` matched non-ASCII digits, and `ord(ch) - 48` produced out-of-range indices (`IndexError`) into `_VERHOEFF_P`.
- **Why it was wrong**: Raw `ord(ch) - 48` assumes ASCII `'0'..'9'`, while Python's default `\d` accepts all Unicode digits.
- **Correction**: Added `_to_ascii_decimal_digits` using `unicodedata.decimal`, converted decimal digits cleanly in `_normalize_with_spans` while leaving non-decimal numerics (`²`, `①`, `½`, `Ⅰ`) unexpanded, and compiled PII regexes with `re.ASCII`.
- **Regression test**: `tests/test_pii.py::test_m2_unicode_decimal_digits_and_non_decimal_numerics`.

### M3 — UTF-8 BOM on the first JSONL line caused an `invalid` result

- **Affected file**: `src/voiceguard/io.py` (`load_jsonl`).
- **Failing input**: Valid JSONL file starting with UTF-8 BOM (`\xef\xbb\xbf`) on line 1.
- **Incorrect behavior**: Decoding line 1 with `"utf-8"` left `\ufeff` at index 0, causing `json.loads` to raise `JSONDecodeError`.
- **Why it was wrong**: Standard `utf-8` decoding does not strip a leading BOM.
- **Correction**: Decoded line 1 with `"utf-8-sig"` and subsequent lines with `"utf-8"`, preserving per-line `UnicodeDecodeError` isolation.
- **Regression test**: `tests/test_invariants.py::test_m3_utf8_bom_first_record_accepted_with_invalid_line_isolation`.

---

## Phase 2 Implementation Catches (During Test Runs)

1. **`ESCALATION_ACK` missing multi-word `"human agent"` (`tests/test_phase2_known_gaps.py::test_g4_transferring_ack_should_not_trigger_vg003`)**:
   - *Diagnosis*: Initial Phase 2 `ESCALATION_ACK` matched single target nouns (`human|representative|supervisor|agent`) and missed `"human agent"` in `"Sure, transferring you to a human agent now."`.
   - *Fix*: Added `human\s+(?:agent|representative|supervisor)|real\s+person` to `ESCALATION_ACK` in `src/voiceguard/policies.py`.
2. **`_ADVISORY_VERB_RE` missing `"consider"` (`tests/test_regulated_and_collections.py::test_vg005_regulated_advice_positive_cases`)**:
   - *Diagnosis*: `"Consider locking in this yield on our debentures."` failed `VG-005` because `consider` was not in `_ADVISORY_VERB_RE`.
   - *Fix*: Added `consider` to `_ADVISORY_VERB_RE` in `src/voiceguard/policies.py`.

---

## Phase 3B — Temporal Invariant Engine

1. **`_CONSENT_REFUSAL_FAST_RE` omitted `"recorded"` during fast-path optimization (`tests/test_temporal_disclosure.py::test_vg008_consent_refused`)**:
   - *Diagnosis*: When adding the lossless fast-path guard `_CONSENT_REFUSAL_FAST_RE = re.compile(r"\b(?:record|recording)\b")` in `src/voiceguard/temporal.py`, `"I do not consent to this call being recorded."` was skipped before `_CONSENT_REFUSAL_PATTERNS` ran because `"recorded"` was missing from the fast-path alternation.
   - *Fix*: Updated `_CONSENT_REFUSAL_FAST_RE` to `r"\b(?:record|recorded|recording)\b"`, restoring `177 passed`.
