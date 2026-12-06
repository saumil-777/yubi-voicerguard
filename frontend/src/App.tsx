import { useEffect, useState } from "react";
import {
  BookOpen,
  FileBarChart2,
  FileSearch,
  LayoutDashboard,
  ShieldCheck,
  ShieldAlert,
} from "lucide-react";
import { fetchHealth } from "./api";
import { AuditorPage } from "./components/AuditorPage";
import { OverviewPage } from "./components/OverviewPage";
import { PolicyExplorerPage } from "./components/PolicyExplorerPage";
import { ReportsPage } from "./components/ReportsPage";
import { ViolationExplorerPage } from "./components/ViolationExplorerPage";
import type { EvaluateJsonlResponse } from "./types";

type NavKey = "overview" | "auditor" | "violations" | "policies" | "reports";

export default function App() {
  const [activeTab, setActiveTab] = useState<NavKey>("overview");
  const [evaluationData, setEvaluationData] =
    useState<EvaluateJsonlResponse | null>(null);
  const [lastFileName, setLastFileName] = useState<string | null>(null);
  const [backendStatus, setBackendStatus] = useState<"checking" | "online" | "offline">(
    "checking"
  );

  useEffect(() => {
    fetchHealth()
      .then(() => setBackendStatus("online"))
      .catch(() => setBackendStatus("offline"));
  }, []);

  const navItems: { key: NavKey; label: string; icon: typeof LayoutDashboard }[] = [
    { key: "overview", label: "Overview", icon: LayoutDashboard },
    { key: "auditor", label: "Conversation Auditor", icon: FileSearch },
    { key: "violations", label: "Violation Explorer", icon: ShieldAlert },
    { key: "policies", label: "Policy Explorer", icon: BookOpen },
    { key: "reports", label: "Reports", icon: FileBarChart2 },
  ];

  const handleEvaluated = (data: EvaluateJsonlResponse, fileName: string) => {
    setEvaluationData(data);
    setLastFileName(fileName);
    setBackendStatus("online");
  };

  return (
    <div className="min-h-screen bg-[#070d1a] text-slate-100 flex flex-col md:flex-row">
      <aside className="w-full md:w-64 shrink-0 border-b md:border-b-0 md:border-r border-slate-800 bg-[#0a1222] p-5 flex flex-col justify-between">
        <div>
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-cyan-500/15 border border-cyan-500/30 text-cyan-400">
              <ShieldCheck className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-base font-bold tracking-tight text-white">
                VoiceGuard
              </h1>
              <p className="text-[11px] text-slate-400">
                Safety & Invariants
              </p>
            </div>
          </div>

          <nav className="mt-7 space-y-1.5">
            {navItems.map((item) => {
              const Icon = item.icon;
              const active = activeTab === item.key;
              return (
                <button
                  key={item.key}
                  onClick={() => setActiveTab(item.key)}
                  className={`flex w-full items-center gap-3 rounded-xl px-3.5 py-2.5 text-sm font-medium transition ${
                    active
                      ? "bg-cyan-500/15 text-cyan-300 border border-cyan-500/30"
                      : "text-slate-400 hover:bg-slate-800/60 hover:text-slate-200 border border-transparent"
                  }`}
                >
                  <Icon className="h-4 w-4 shrink-0" />
                  <span>{item.label}</span>
                </button>
              );
            })}
          </nav>
        </div>

        <div className="mt-6 rounded-xl border border-slate-800 bg-[#070d1a] p-3 text-xs">
          <div className="flex items-center justify-between">
            <span className="text-slate-400">FastAPI Backend</span>
            <span
              className={`inline-flex items-center gap-1.5 font-medium ${
                backendStatus === "online"
                  ? "text-emerald-400"
                  : backendStatus === "offline"
                    ? "text-rose-400"
                    : "text-amber-400"
              }`}
            >
              <span
                className={`h-2 w-2 rounded-full ${
                  backendStatus === "online"
                    ? "bg-emerald-400"
                    : backendStatus === "offline"
                      ? "bg-rose-400"
                      : "bg-amber-400"
                }`}
              />
              {backendStatus}
            </span>
          </div>
        </div>
      </aside>

      <main className="flex-1 p-6 md:p-8 max-w-7xl w-full mx-auto">
        {activeTab === "overview" && (
          <OverviewPage
            data={evaluationData}
            lastFileName={lastFileName}
            onNavigateToAuditor={() => setActiveTab("auditor")}
          />
        )}
        {activeTab === "auditor" && (
          <AuditorPage
            onEvaluated={handleEvaluated}
            latestData={evaluationData}
          />
        )}
        {activeTab === "violations" && (
          <ViolationExplorerPage data={evaluationData} />
        )}
        {activeTab === "policies" && <PolicyExplorerPage />}
        {activeTab === "reports" && <ReportsPage data={evaluationData} />}
      </main>
    </div>
  );
}
