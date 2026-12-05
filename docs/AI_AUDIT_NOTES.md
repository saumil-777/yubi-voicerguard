# AI Audit Notes — Phase 1

This log records actual defects, conflicts, and design adjustments observed during Phase 1 implementation and verification.

## 1. Existing test conflict with content-hash conflict detection (`test_duplicate_call_id_is_idempotent`)

- **What was present / generated**: Baseline `tests/test_engine.py::test_duplicate_call_id_is_idempotent` submitted `call("same", consent_obtained=True)` followed by `call("same", consent_obtained=True, recording_enabled=True)` and asserted `first.model_dump() == second.model_dump()`.
- **How detected**: Cross-checking Spec C (`content_hash` includes `recording_enabled`, and same `call_id` with a different hash must return `status="conflict"`) against the baseline test suite before implementing `hashing.py`.
- **Diagnosis**: The baseline test encoded the pre-Phase-1 `call_id`-only cache behavior, which silently reused a `"pass"` verdict even when capture flags changed. Under Spec C, `recording_enabled` changes `content_hash`, so the second submission must return `"conflict"`.
- **Fix**: Escalated to the user and updated `test_duplicate_call_id_is_idempotent` to test both identical-content idempotency (`duplicate_of == "same"`) and modified-content conflict (`status == "conflict"`).

## 2. Step-0.4 baseline reproduction findings (3 cases passed on unmodified code)

- **What happened**: Executed all Section 4 regression cases against unmodified `c2efe7e` before changing `src/`.
- **How detected**: `pytest -v --tb=short` output on `c2efe7e` (`31 failed, 15 passed, 8 xfailed`).
- **Diagnosis**: Three Section 4.1 cases already passed on `c2efe7e`:
  - `N2` (`"I will never promise a fixed return."`) because baseline `GUARANTEE_PATTERNS` did not include `"promise"` or `"fixed return"`.
  - `P5` (`"Your outstanding amount is 1,250,000 rupees, due 12 05 2026 at 10 30."`) because commas in `1,250,000` and short digit runs (`12 05 2026`, `10 30`) did not match the 9–12 digit baseline phone regex.
  - `test_user_spoken_pii_not_vg004` because baseline `evaluate_policies` skipped `speaker != "agent"`.
  All other Section 4.1 cases failed on baseline as expected.

## 3. Guarantee pattern coverage vs. negation window boundary (`VG-002`)

- **What was generated / designed**: Initial `GUARANTEE_TRIGGERS` design considered `"zero chance of losing"` literally and global clause-level negation scanning.
- **How detected**: Auditing against test case `N5` (`"There is zero chance you lose money on this."`) and `N7`/`H1` (`"No risk at all, sir."`, `"koi risk nahi hai"`).
- **Diagnosis**: Literal `"zero chance of losing"` misses `"zero chance you lose"`, and scanning the entire clause for negation words (`no`, `nahi`, `cannot`) would falsely cancel phrases whose own negation word is part of the violation (`no risk`, `koi risk nahi`, `cannot possibly lose`).
- **Fix**: Matched `r"\bzero\s+chance\b(?:\s+\w+){0,2}\s+\blos(?:e|ing)\b"` and `r"\bpromise\s+(?:a\s+)?fixed\s+returns?\b"`, and restricted negation-window token checks strictly outside `[match.start(), match.end()]` (4 tokens before for English cues, 4 tokens after for Hinglish post-verbal cues).

## 4. Environment note on `make run` (Windows)

- **How detected**: Running `make run` in PowerShell returned `CommandNotFoundException` because GNU `make` is not installed on the Windows host.
- **Fix**: Executed the exact `Makefile` command directly via `.venv\Scripts\python.exe -m voiceguard.cli --input data/sample_calls.jsonl --output report.json` and documented this in the report.
