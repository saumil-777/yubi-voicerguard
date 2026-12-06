import { useState } from "react";
import { Download } from "lucide-react";
import type { EvaluateJsonlResponse } from "../types";
import { StatusBadge } from "./Badges";

interface ReportsPageProps {
  data: EvaluateJsonlResponse | null;
}

export function ReportsPage({ data }: ReportsPageProps) {
  const [selectedIdx, setSelectedIdx] = useState<number>(0);

  if (!data) {
    return (
      <div className="rounded-2xl border border-slate-800 bg-[#0d172a] p-8 text-center text-sm text-slate-400">
        Run a JSONL evaluation in Conversation Auditor to generate and download
        a report.
      </div>
    );
  }

  const { summary, results } = data;
  const selected = results[selectedIdx] ?? results[0];

  const handleDownload = () => {
    const payload = {
      summary: data.summary,
      invalid_records: data.invalid_records,
      results: data.results,
    };
    const blob = new Blob([JSON.stringify(payload, null, 2)], {
      type: "application/json",
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "voiceguard-report.json";
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-semibold text-white">Audit Reports</h2>
          <p className="text-sm text-slate-400">
            Aggregate metrics, rule-wise breakdown, and downloadable JSON
            report.
          </p>
        </div>
        <button
          onClick={handleDownload}
          className="inline-flex items-center gap-2 rounded-xl bg-cyan-500 px-4 py-2.5 text-sm font-semibold text-slate-950 transition hover:bg-cyan-400"
        >
          <Download className="h-4 w-4" />
          Download JSON Report
        </button>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <div className="rounded-2xl border border-slate-800 bg-[#0d172a] p-5">
          <h3 className="text-sm font-semibold text-white">Summary Metrics</h3>
          <dl className="mt-4 grid grid-cols-2 gap-3 text-sm">
            {[
              ["Records Total", summary.records_total],
              ["Unique Calls", summary.unique_calls],
              ["Pass", summary.pass],
              ["Review", summary.review],
              ["Fail", summary.fail],
              ["Invalid", summary.invalid],
              ["Duplicates", summary.duplicates],
              ["Conflicts", summary.conflicts],
              [
                "Compliance Rate",
                `${(summary.compliance_rate * 100).toFixed(2)}%`,
              ],
              ["Critical Findings", summary.critical_findings],
            ].map(([label, val]) => (
              <div
                key={String(label)}
                className="rounded-xl border border-slate-800 bg-[#070d1a] p-3"
              >
                <dt className="text-xs text-slate-400">{label}</dt>
                <dd className="mt-1 font-mono text-base font-semibold text-white">
                  {val}
                </dd>
              </div>
            ))}
          </dl>
        </div>

        <div className="rounded-2xl border border-slate-800 bg-[#0d172a] p-5">
          <h3 className="text-sm font-semibold text-white">
            Rule-wise Violation Counts
          </h3>
          <div className="mt-4 overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead>
                <tr className="border-b border-slate-800 text-xs uppercase text-slate-400">
                  <th className="pb-2">Rule ID</th>
                  <th className="pb-2 text-right">Unique-Call Count</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {Object.keys(summary.rule_counts).length === 0 ? (
                  <tr>
                    <td colSpan={2} className="py-6 text-center text-slate-500">
                      No violations recorded.
                    </td>
                  </tr>
                ) : (
                  Object.entries(summary.rule_counts)
                    .sort(([a], [b]) => a.localeCompare(b))
                    .map(([rule, count]) => (
                      <tr key={rule}>
                        <td className="py-2.5 font-mono text-cyan-400">
                          {rule}
                        </td>
                        <td className="py-2.5 text-right font-mono text-white">
                          {count}
                        </td>
                      </tr>
                    ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      {selected && (
        <div className="rounded-2xl border border-slate-800 bg-[#0d172a] p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h3 className="text-sm font-semibold text-white">
              Individual Call Inspector
            </h3>
            <select
              aria-label="Select call result"
              value={selectedIdx}
              onChange={(e) => setSelectedIdx(Number(e.target.value))}
              className="rounded-xl border border-slate-800 bg-[#070d1a] px-3 py-2 text-xs font-mono text-slate-200 focus:border-cyan-500 focus:outline-none"
            >
              {results.map((r, idx) => (
                <option key={idx} value={idx}>
                  #{r.line ?? idx + 1} · {r.call_id || r.call_id_ref || "N/A"} (
                  {r.status})
                </option>
              ))}
            </select>
          </div>
          <div className="flex items-center gap-3">
            <StatusBadge status={selected.status} />
            <span className="font-mono text-xs text-slate-400">
              hash: {selected.content_hash ?? "N/A"}
            </span>
          </div>
          <pre className="max-h-72 overflow-auto rounded-xl border border-slate-800 bg-[#070d1a] p-4 font-mono text-xs text-slate-300">
            {JSON.stringify(selected, null, 2)}
          </pre>
        </div>
      )}
    </div>
  );
}
