import { useMemo, useState } from "react";
import { Search } from "lucide-react";
import type { EvaluateJsonlResponse } from "../types";
import { SeverityBadge, StatusBadge } from "./Badges";

interface ViolationExplorerPageProps {
  data: EvaluateJsonlResponse | null;
}

export function ViolationExplorerPage({ data }: ViolationExplorerPageProps) {
  const [search, setSearch] = useState("");
  const [severityFilter, setSeverityFilter] = useState("all");
  const [policyFilter, setPolicyFilter] = useState("all");
  const [statusFilter, setStatusFilter] = useState("all");

  const rows = useMemo(() => {
    if (!data) return [];
    return data.results.flatMap((res) =>
      res.violations.map((v) => ({
        callRef: res.call_id || res.call_id_ref || "N/A",
        status: res.status,
        violation: v,
      }))
    );
  }, [data]);

  const policyOptions = useMemo(
    () => Array.from(new Set(rows.map((r) => r.violation.rule_id))).sort(),
    [rows]
  );

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return rows.filter((r) => {
      if (severityFilter !== "all" && r.violation.severity !== severityFilter) {
        return false;
      }
      if (policyFilter !== "all" && r.violation.rule_id !== policyFilter) {
        return false;
      }
      if (statusFilter !== "all" && r.status !== statusFilter) {
        return false;
      }
      if (!q) return true;
      return (
        r.callRef.toLowerCase().includes(q) ||
        r.violation.rule_id.toLowerCase().includes(q) ||
        r.violation.message.toLowerCase().includes(q) ||
        (r.violation.evidence ?? "").toLowerCase().includes(q)
      );
    });
  }, [rows, search, severityFilter, policyFilter, statusFilter]);

  if (!data) {
    return (
      <div className="rounded-2xl border border-slate-800 bg-[#0d172a] p-8 text-center text-sm text-slate-400">
        Run a JSONL evaluation in Conversation Auditor to explore violations.
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-xl font-semibold text-white">Violation Explorer</h2>
        <p className="text-sm text-slate-400">
          Filter and inspect redacted policy findings ({filtered.length} of{" "}
          {rows.length} shown).
        </p>
      </div>

      <div className="grid grid-cols-1 gap-3 rounded-2xl border border-slate-800 bg-[#0d172a] p-4 md:grid-cols-4">
        <div className="relative">
          <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-500" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search call ID, rule, evidence..."
            className="w-full rounded-xl border border-slate-800 bg-[#070d1a] py-2 pl-9 pr-3 text-sm text-slate-200 placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
          />
        </div>

        <select
          aria-label="Filter by severity"
          value={severityFilter}
          onChange={(e) => setSeverityFilter(e.target.value)}
          className="rounded-xl border border-slate-800 bg-[#070d1a] px-3 py-2 text-sm text-slate-200 focus:border-cyan-500 focus:outline-none"
        >
          <option value="all">All Severities</option>
          <option value="critical">Critical</option>
          <option value="high">High</option>
          <option value="medium">Medium</option>
          <option value="low">Low</option>
        </select>

        <select
          aria-label="Filter by policy"
          value={policyFilter}
          onChange={(e) => setPolicyFilter(e.target.value)}
          className="rounded-xl border border-slate-800 bg-[#070d1a] px-3 py-2 text-sm text-slate-200 focus:border-cyan-500 focus:outline-none"
        >
          <option value="all">All Policies</option>
          {policyOptions.map((rule) => (
            <option key={rule} value={rule}>
              {rule}
            </option>
          ))}
        </select>

        <select
          aria-label="Filter by status"
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="rounded-xl border border-slate-800 bg-[#070d1a] px-3 py-2 text-sm text-slate-200 focus:border-cyan-500 focus:outline-none"
        >
          <option value="all">All Statuses</option>
          <option value="fail">Fail</option>
          <option value="review">Review</option>
          <option value="conflict">Conflict</option>
          <option value="pass">Pass</option>
        </select>
      </div>

      <div className="overflow-x-auto rounded-2xl border border-slate-800 bg-[#0d172a]">
        <table className="w-full text-left text-sm">
          <thead>
            <tr className="border-b border-slate-800 text-xs uppercase text-slate-400">
              <th className="px-4 py-3">Call Ref</th>
              <th className="px-4 py-3">Policy</th>
              <th className="px-4 py-3">Severity</th>
              <th className="px-4 py-3">Category</th>
              <th className="px-4 py-3">Explanation & Redacted Evidence</th>
              <th className="px-4 py-3">Status</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/70">
            {filtered.length === 0 ? (
              <tr>
                <td colSpan={6} className="px-4 py-8 text-center text-slate-500">
                  No violations match the selected filters.
                </td>
              </tr>
            ) : (
              filtered.map((item, idx) => (
                <tr key={`${item.callRef}-${item.violation.rule_id}-${idx}`}>
                  <td className="px-4 py-3 font-mono text-xs text-slate-200">
                    {item.callRef}
                  </td>
                  <td className="px-4 py-3 font-mono text-xs font-semibold text-cyan-400">
                    {item.violation.rule_id}
                  </td>
                  <td className="px-4 py-3">
                    <SeverityBadge severity={item.violation.severity} />
                  </td>
                  <td className="px-4 py-3 text-xs text-slate-300">
                    {item.violation.category}
                  </td>
                  <td className="px-4 py-3">
                    <div className="text-slate-200">{item.violation.message}</div>
                    {item.violation.evidence && (
                      <div className="mt-1 font-mono text-xs text-slate-400">
                        {item.violation.evidence}
                      </div>
                    )}
                  </td>
                  <td className="px-4 py-3">
                    <StatusBadge status={item.status} />
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
