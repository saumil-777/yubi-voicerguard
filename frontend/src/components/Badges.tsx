import type { EvaluationResult, Violation } from "../types";

export function StatusBadge({ status }: { status: EvaluationResult["status"] }) {
  const styles: Record<EvaluationResult["status"], string> = {
    pass: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
    review: "bg-amber-500/15 text-amber-300 border-amber-500/30",
    fail: "bg-rose-500/15 text-rose-300 border-rose-500/30",
    invalid: "bg-slate-500/20 text-slate-300 border-slate-500/30",
    error: "bg-red-500/20 text-red-300 border-red-500/30",
    conflict: "bg-purple-500/15 text-purple-300 border-purple-500/30",
  };
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-semibold uppercase tracking-wide ${styles[status]}`}
    >
      {status}
    </span>
  );
}

export function SeverityBadge({ severity }: { severity: Violation["severity"] }) {
  const styles: Record<Violation["severity"], string> = {
    critical: "bg-rose-500/20 text-rose-300 border-rose-500/40",
    high: "bg-orange-500/15 text-orange-300 border-orange-500/35",
    medium: "bg-amber-500/15 text-amber-300 border-amber-500/30",
    low: "bg-cyan-500/15 text-cyan-300 border-cyan-500/30",
  };
  return (
    <span
      className={`inline-flex items-center rounded-md border px-2 py-0.5 text-xs font-semibold uppercase tracking-wide ${styles[severity]}`}
    >
      {severity}
    </span>
  );
}
