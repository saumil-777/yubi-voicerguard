import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  Activity,
  AlertOctagon,
  CheckCircle2,
  FileSearch,
  ShieldAlert,
  UploadCloud,
} from "lucide-react";
import type { EvaluateJsonlResponse } from "../types";
import { StatusBadge } from "./Badges";

interface OverviewPageProps {
  data: EvaluateJsonlResponse | null;
  lastFileName: string | null;
  onNavigateToAuditor: () => void;
}

export function OverviewPage({
  data,
  lastFileName,
  onNavigateToAuditor,
}: OverviewPageProps) {
  if (!data) {
    return (
      <div className="rounded-2xl border border-slate-800 bg-[#0d172a] p-10 text-center">
        <div className="mx-auto mb-4 flex h-14 w-14 items-center justify-center rounded-2xl border border-cyan-500/30 bg-cyan-500/10 text-cyan-400">
          <UploadCloud className="h-7 w-7" />
        </div>
        <h2 className="text-xl font-semibold text-white">
          No Evaluation Loaded Yet
        </h2>
        <p className="mx-auto mt-2 max-w-md text-sm text-slate-400">
          Upload a JSONL conversation dataset in the Conversation Auditor to run
          the VoiceGuard backend engine and populate live compliance metrics.
        </p>
        <button
          onClick={onNavigateToAuditor}
          className="mt-6 inline-flex items-center gap-2 rounded-xl bg-cyan-500 px-5 py-2.5 text-sm font-semibold text-slate-950 transition hover:bg-cyan-400"
        >
          <FileSearch className="h-4 w-4" />
          Open Conversation Auditor
        </button>
      </div>
    );
  }

  const { summary, results } = data;
  const ruleChartData = Object.entries(summary.rule_counts)
    .map(([rule, count]) => ({ rule, count }))
    .sort((a, b) => a.rule.localeCompare(b.rule));

  const statusChartData = [
    { name: "Pass", value: summary.pass, color: "#10b981" },
    { name: "Review", value: summary.review, color: "#f59e0b" },
    { name: "Fail", value: summary.fail, color: "#f43f5e" },
    { name: "Invalid", value: summary.invalid, color: "#64748b" },
    { name: "Conflict", value: summary.conflicts, color: "#a855f7" },
  ].filter((d) => d.value > 0);

  const kpis = [
    {
      label: "Total Calls",
      value: summary.records_total,
      sub: `${summary.unique_calls} unique`,
      icon: Activity,
      accent: "text-cyan-400",
    },
    {
      label: "Compliance Rate",
      value: `${(summary.compliance_rate * 100).toFixed(1)}%`,
      sub: `${summary.pass} pass / ${summary.review} review / ${summary.fail} fail`,
      icon: CheckCircle2,
      accent: "text-emerald-400",
    },
    {
      label: "Total Violations",
      value: summary.violation_count,
      sub: `${summary.invalid} invalid, ${summary.errors} errors`,
      icon: ShieldAlert,
      accent: "text-amber-400",
    },
    {
      label: "Critical Findings",
      value: summary.critical_findings,
      sub: `${summary.wall_time_seconds}s (${summary.throughput_calls_per_second} calls/s)`,
      icon: AlertOctagon,
      accent: "text-rose-400",
    },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-xl font-semibold text-white">
            Compliance Overview
          </h2>
          <p className="text-sm text-slate-400">
            Live backend evaluation results
            {lastFileName ? ` for ${lastFileName}` : ""} · Policy{" "}
            <span className="font-mono text-cyan-400">{data.policy_version}</span>
          </p>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {kpis.map((kpi) => {
          const Icon = kpi.icon;
          return (
            <div
              key={kpi.label}
              className="rounded-2xl border border-slate-800 bg-[#0d172a] p-5"
            >
              <div className="flex items-center justify-between">
                <span className="text-xs font-medium uppercase tracking-wider text-slate-400">
                  {kpi.label}
                </span>
                <Icon className={`h-5 w-5 ${kpi.accent}`} />
              </div>
              <div className="mt-3 text-3xl font-bold text-white">
                {kpi.value}
              </div>
              <div className="mt-1 text-xs text-slate-400">{kpi.sub}</div>
            </div>
          );
        })}
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <div className="rounded-2xl border border-slate-800 bg-[#0d172a] p-5 lg:col-span-2">
          <h3 className="text-sm font-semibold text-white">
            Rule-wise Violations (Unique Calls)
          </h3>
          <p className="mt-0.5 text-xs text-slate-400">
            Counts from VoiceGuard metrics.summarize rule_counts
          </p>
          <div className="mt-4 h-64 w-full">
            {ruleChartData.length === 0 ? (
              <div className="flex h-full items-center justify-center text-sm text-slate-500">
                Zero policy violations detected in this batch.
              </div>
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={ruleChartData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis dataKey="rule" stroke="#94a3b8" fontSize={12} />
                  <YAxis
                    stroke="#94a3b8"
                    fontSize={12}
                    allowDecimals={false}
                  />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "#0f172a",
                      borderColor: "#334155",
                      borderRadius: "0.75rem",
                      color: "#f8fafc",
                    }}
                  />
                  <Bar dataKey="count" fill="#22d3ee" radius={[6, 6, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            )}
          </div>
        </div>

        <div className="rounded-2xl border border-slate-800 bg-[#0d172a] p-5">
          <h3 className="text-sm font-semibold text-white">
            Status Distribution
          </h3>
          <p className="mt-0.5 text-xs text-slate-400">
            Pass / Review / Fail / Invalid / Conflict
          </p>
          <div className="mt-4 h-52 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie
                  data={statusChartData}
                  dataKey="value"
                  nameKey="name"
                  innerRadius={48}
                  outerRadius={78}
                  paddingAngle={3}
                >
                  {statusChartData.map((entry) => (
                    <Cell key={entry.name} fill={entry.color} />
                  ))}
                </Pie>
                <Tooltip
                  contentStyle={{
                    backgroundColor: "#0f172a",
                    borderColor: "#334155",
                    borderRadius: "0.75rem",
                    color: "#f8fafc",
                  }}
                />
              </PieChart>
            </ResponsiveContainer>
          </div>
          <div className="mt-2 flex flex-wrap justify-center gap-3 text-xs">
            {statusChartData.map((item) => (
              <div key={item.name} className="flex items-center gap-1.5">
                <span
                  className="h-2.5 w-2.5 rounded-full"
                  style={{ backgroundColor: item.color }}
                />
                <span className="text-slate-300">
                  {item.name}: {item.value}
                </span>
              </div>
            ))}
          </div>
        </div>
      </div>

      <div className="rounded-2xl border border-slate-800 bg-[#0d172a] p-5">
        <h3 className="text-sm font-semibold text-white">
          Recent Evaluation Activity
        </h3>
        <div className="mt-4 overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead>
              <tr className="border-b border-slate-800 text-xs uppercase text-slate-400">
                <th className="pb-3 pr-4">Line</th>
                <th className="pb-3 pr-4">Call Reference</th>
                <th className="pb-3 pr-4">Status</th>
                <th className="pb-3 pr-4">Violations</th>
                <th className="pb-3">Latency (ms)</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {results.slice(0, 12).map((row, idx) => (
                <tr key={`${row.line ?? idx}-${row.call_id_ref ?? idx}`}>
                  <td className="py-3 pr-4 font-mono text-xs text-slate-400">
                    {row.line ?? idx + 1}
                  </td>
                  <td className="py-3 pr-4 font-mono text-xs text-slate-200">
                    {row.call_id || row.call_id_ref || "N/A"}
                  </td>
                  <td className="py-3 pr-4">
                    <StatusBadge status={row.status} />
                  </td>
                  <td className="py-3 pr-4 text-xs text-slate-300">
                    {row.error ? (
                      <span className="text-rose-300">{row.error}</span>
                    ) : row.violations.length === 0 ? (
                      <span className="text-slate-500">None</span>
                    ) : (
                      row.violations.map((v) => v.rule_id).join(", ")
                    )}
                  </td>
                  <td className="py-3 font-mono text-xs text-slate-400">
                    {row.duration_ms.toFixed(3)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
