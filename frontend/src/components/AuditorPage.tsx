import { useState, type ChangeEvent } from "react";
import { AlertCircle, CheckCircle2, Loader2, Play, Upload } from "lucide-react";
import { evaluateJsonlContent } from "../api";
import type { EvaluateJsonlResponse } from "../types";
import { SeverityBadge, StatusBadge } from "./Badges";

interface AuditorPageProps {
  onEvaluated: (data: EvaluateJsonlResponse, fileName: string) => void;
  latestData: EvaluateJsonlResponse | null;
}

export function AuditorPage({ onEvaluated, latestData }: AuditorPageProps) {
  const [jsonlText, setJsonlText] = useState("");
  const [fileName, setFileName] = useState("uploaded.jsonl");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const handleFileUpload = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setError(null);
    setSuccessMsg(null);
    setFileName(file.name);
    const text = await file.text();
    setJsonlText(text);
  };

  const handleEvaluate = async () => {
    if (!jsonlText.trim()) {
      setError("Please upload or paste a JSONL dataset before running evaluation.");
      return;
    }
    setLoading(true);
    setError(null);
    setSuccessMsg(null);
    try {
      const result = await evaluateJsonlContent(jsonlText);
      onEvaluated(result, fileName);
      setSuccessMsg(
        `Evaluated ${result.summary.records_total} records in ${result.summary.wall_time_seconds}s (${result.summary.pass} pass, ${result.summary.review} review, ${result.summary.fail} fail, ${result.summary.invalid} invalid).`
      );
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Failed to evaluate JSONL against FastAPI backend."
      );
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-xl font-semibold text-white">
          Conversation Auditor
        </h2>
        <p className="text-sm text-slate-400">
          Upload a JSONL file or paste conversation records to run live
          evaluation via <span className="font-mono text-cyan-400">POST /evaluate-jsonl</span>.
        </p>
      </div>

      <div className="rounded-2xl border border-slate-800 bg-[#0d172a] p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <label className="inline-flex cursor-pointer items-center gap-2 rounded-xl border border-slate-700 bg-slate-900 px-4 py-2.5 text-sm font-medium text-slate-200 transition hover:border-cyan-500/50 hover:text-cyan-300">
            <Upload className="h-4 w-4 text-cyan-400" />
            <span>Upload JSONL File</span>
            <input
              type="file"
              accept=".jsonl,.txt,.json"
              onChange={handleFileUpload}
              className="hidden"
            />
          </label>
          <span className="font-mono text-xs text-slate-400">
            Active input: {fileName}
          </span>
        </div>

        <textarea
          value={jsonlText}
          onChange={(e) => setJsonlText(e.target.value)}
          rows={8}
          placeholder='{"call_id": "call-001", "consent_obtained": true, "recording_enabled": true, "turns": [{"speaker": "agent", "text": "This call is being recorded."}]}'
          className="w-full rounded-xl border border-slate-800 bg-[#070d1a] p-4 font-mono text-xs text-slate-200 placeholder-slate-600 focus:border-cyan-500 focus:outline-none"
        />

        <div className="flex flex-wrap items-center gap-4">
          <button
            onClick={handleEvaluate}
            disabled={loading}
            className="inline-flex items-center gap-2 rounded-xl bg-cyan-500 px-5 py-2.5 text-sm font-semibold text-slate-950 transition hover:bg-cyan-400 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {loading ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <Play className="h-4 w-4" />
            )}
            {loading ? "Evaluating..." : "Run Evaluation"}
          </button>
        </div>

        {error && (
          <div className="flex items-start gap-2.5 rounded-xl border border-rose-500/40 bg-rose-500/10 p-3.5 text-sm text-rose-200">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
            <span>{error}</span>
          </div>
        )}

        {successMsg && (
          <div className="flex items-start gap-2.5 rounded-xl border border-emerald-500/40 bg-emerald-500/10 p-3.5 text-sm text-emerald-200">
            <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
            <span>{successMsg}</span>
          </div>
        )}
      </div>

      {latestData && (
        <div className="space-y-3">
          <h3 className="text-sm font-semibold text-white">
            Per-Call Results ({latestData.results.length})
          </h3>
          {latestData.results.map((res, idx) => (
            <div
              key={`${res.line ?? idx}-${res.call_id_ref ?? idx}`}
              className="rounded-2xl border border-slate-800 bg-[#0d172a] p-4"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-3">
                  <span className="font-mono text-xs text-slate-500">
                    #{res.line ?? idx + 1}
                  </span>
                  <span className="font-mono text-sm font-semibold text-white">
                    {res.call_id || res.call_id_ref || "Unknown Call"}
                  </span>
                  <StatusBadge status={res.status} />
                </div>
                <span className="font-mono text-xs text-slate-400">
                  {res.duration_ms.toFixed(3)} ms
                </span>
              </div>

              {res.error && (
                <div className="mt-3 rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 font-mono text-xs text-rose-200">
                  {res.error}
                </div>
              )}

              {res.violations.length > 0 && (
                <div className="mt-3 space-y-2">
                  {res.violations.map((v, vIdx) => (
                    <div
                      key={`${v.rule_id}-${vIdx}`}
                      className="rounded-xl border border-slate-800 bg-[#070d1a] p-3"
                    >
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono text-xs font-bold text-cyan-400">
                          {v.rule_id}
                        </span>
                        <SeverityBadge severity={v.severity} />
                        <span className="text-xs text-slate-400">
                          {v.category}
                        </span>
                        {v.turn_index !== null && (
                          <span className="font-mono text-xs text-slate-500">
                            turn {v.turn_index}
                          </span>
                        )}
                      </div>
                      <p className="mt-1.5 text-sm text-slate-200">{v.message}</p>
                      {v.evidence && (
                        <p className="mt-1 font-mono text-xs text-slate-400">
                          Evidence: {v.evidence}
                        </p>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
