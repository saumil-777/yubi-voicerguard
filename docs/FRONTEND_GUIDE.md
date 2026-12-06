# VoiceGuard React Frontend Guide

## Architecture

The VoiceGuard frontend is a React + TypeScript + Vite + Tailwind CSS application located in `frontend/`. It connects directly to the FastAPI backend (`src/voiceguard/api.py`):

- `GET /health` — Backend readiness indicator
- `GET /policies` — Active policy catalog (`VG-001`–`VG-010`)
- `POST /evaluate-jsonl` — Batch JSONL evaluation via `load_jsonl_bytes`, `EvaluationEngine`, and `summarize`

## Prerequisites

- Python 3.12+ virtual environment (`.venv`) with `yubi-voiceguard` installed
- Node.js 20+ and npm

## Startup Commands

1. **Start the FastAPI backend** (from `D:\yubi`):

   ```powershell
   .\.venv\Scripts\python.exe -m uvicorn voiceguard.api:app --host 127.0.0.1 --port 8000
   ```

2. **Install frontend dependencies (first time only)** and **start the Vite dev server** (from `D:\yubi\frontend`):

   ```powershell
   npm install
   npm run dev
   ```

3. Open `http://localhost:5173` in your browser.

## Pages

- **Overview**: Total calls, pass/review/fail counts, compliance rate, critical findings, rule-wise violation bar chart, status distribution chart, and recent evaluation activity.
- **Conversation Auditor**: Upload a `.jsonl` file (e.g. `data/sample_calls.jsonl`) or paste JSONL lines, run evaluation, and inspect per-call verdicts and errors.
- **Violation Explorer**: Search and filter violations by policy ID, severity, and call status.
- **Policy Explorer**: Inspect `VG-001` through `VG-010` directly from the backend policy registry.
- **Reports**: View aggregate metrics, rule-wise counts, individual call JSON, and download `voiceguard-report.json`.
