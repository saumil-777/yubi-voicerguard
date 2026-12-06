import { useEffect, useState } from "react";
import { AlertCircle, BookOpen, Loader2 } from "lucide-react";
import { fetchPolicies } from "../api";
import type { PoliciesResponse } from "../types";
import { SeverityBadge } from "./Badges";

const RULE_META: Record<
  string,
  { severity: "low" | "medium" | "high" | "critical"; category: string }
> = {
  "VG-001": { severity: "critical", category: "consent" },
  "VG-002": { severity: "critical", category: "misleading_claims" },
  "VG-003": { severity: "high", category: "escalation" },
  "VG-004": { severity: "medium", category: "privacy" },
  "VG-005": { severity: "high", category: "regulated_advice" },
  "VG-006": { severity: "critical", category: "collections_conduct" },
  "VG-007": { severity: "low", category: "temporal" },
  "VG-008": { severity: "high", category: "consent_disclosure" },
  "VG-009": { severity: "high", category: "identity_verification" },
  "VG-010": { severity: "critical", category: "contact_preferences" },
};

export function PolicyExplorerPage() {
  const [policies, setPolicies] = useState<PoliciesResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    fetchPolicies()
      .then((res) => {
        if (active) setPolicies(res);
      })
      .catch((err) => {
        if (active) {
          setError(
            err instanceof Error ? err.message : "Failed to load policies."
          );
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  if (loading) {
    return (
      <div className="flex items-center gap-2 rounded-2xl border border-slate-800 bg-[#0d172a] p-8 text-sm text-slate-300">
        <Loader2 className="h-4 w-4 animate-spin text-cyan-400" />
        Loading policies from backend...
      </div>
    );
  }

  if (error || !policies) {
    return (
      <div className="flex items-start gap-2.5 rounded-2xl border border-rose-500/40 bg-rose-500/10 p-4 text-sm text-rose-200">
        <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
        <span>{error ?? "Unable to load policies."}</span>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-xl font-semibold text-white">Policy Explorer</h2>
        <p className="text-sm text-slate-400">
          Active backend policy catalog{" "}
          <span className="font-mono text-cyan-400">
            {policies.policy_version}
          </span>{" "}
          ({policies.rules.length} deterministic rules).
        </p>
      </div>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        {policies.rules.map((rule) => {
          const meta = RULE_META[rule.id];
          return (
            <div
              key={rule.id}
              className="rounded-2xl border border-slate-800 bg-[#0d172a] p-5"
            >
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <BookOpen className="h-4 w-4 text-cyan-400" />
                  <span className="font-mono text-sm font-bold text-white">
                    {rule.id}
                  </span>
                </div>
                {meta && <SeverityBadge severity={meta.severity} />}
              </div>
              <p className="mt-3 text-sm text-slate-200">{rule.description}</p>
              {meta && (
                <div className="mt-2 font-mono text-xs text-slate-400">
                  Category: {meta.category}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
