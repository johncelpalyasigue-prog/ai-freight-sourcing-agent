import React, { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { FlaskConical, Pause, Play, RefreshCw, ShieldAlert } from "lucide-react";
import { api, DashboardStats } from "../api/client";

interface TopControlBarProps {
  stats?: DashboardStats;
}

export const TopControlBar: React.FC<TopControlBarProps> = ({ stats }) => {
  const qc = useQueryClient();
  const [toast, setToast] = useState<string | null>(null);

  const togglePause = useMutation({
    mutationFn: () => (stats?.automation_paused ? api.resumeScheduler() : api.pauseScheduler()),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["stats"] }),
  });

  const toggleDryRun = useMutation({
    mutationFn: () => api.updateSettings({ dry_run_mode: !stats?.dry_run_mode }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["stats"] });
      qc.invalidateQueries({ queryKey: ["settings"] });
    },
  });

  const pollNow = useMutation({
    mutationFn: () => api.pollNow(),
    onSuccess: (res) => {
      qc.invalidateQueries();
      setToast(`Synced: ${res.replies_processed} replies, ${res.outreach_sent} sent, ${res.followups_sent} follow-ups`);
      setTimeout(() => setToast(null), 4000);
    },
  });

  const quotaPct = stats
    ? Math.min(100, Math.round((stats.emails_sent_today / Math.max(1, stats.daily_email_limit)) * 100))
    : 0;

  return (
    <header className="sticky top-0 z-20 flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 bg-white/95 px-6 py-3 backdrop-blur">
      <div className="flex items-center gap-2.5 flex-wrap">
        <span
          className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-semibold ${
            stats?.automation_paused
              ? "border-rose-300 bg-rose-50 text-rose-800"
              : "border-emerald-300 bg-emerald-50 text-emerald-800"
          }`}
        >
          <span
            className={`h-2 w-2 rounded-full ${
              stats?.automation_paused ? "bg-rose-500" : "animate-pulse bg-emerald-500"
            }`}
          />
          {stats?.automation_paused ? "FB & Alibaba: PAUSED" : "FB & Alibaba: LIVE"}
        </span>

        {stats?.dry_run_mode ? (
          <button
            onClick={() => toggleDryRun.mutate()}
            title="Email channel only — click to switch Email to Live Mode (FB & Alibaba run Live separately)"
            className="inline-flex items-center gap-1.5 rounded-full border border-amber-300 bg-amber-50 px-3 py-1 text-xs font-semibold text-amber-800 hover:bg-amber-100"
          >
            <FlaskConical className="h-3.5 w-3.5" />
            Email: Dry-Run
          </button>
        ) : (
          <button
            onClick={() => toggleDryRun.mutate()}
            title="Email channel only — click to switch Email back to Dry-Run"
            className="inline-flex items-center gap-1.5 rounded-full border border-emerald-300 bg-emerald-50 px-3 py-1 text-xs font-semibold text-emerald-800 hover:bg-emerald-100"
          >
            <ShieldAlert className="h-3.5 w-3.5" />
            Email: LIVE
          </button>
        )}

        <button
          onClick={() => togglePause.mutate()}
          disabled={togglePause.isPending}
          className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-semibold transition ${
            stats?.automation_paused
              ? "border-emerald-300 bg-emerald-600 text-white hover:bg-emerald-700"
              : "border-slate-300 bg-white text-slate-700 hover:bg-slate-50"
          }`}
        >
          {stats?.automation_paused ? (
            <>
              <Play className="h-3.5 w-3.5" /> Resume Agent
            </>
          ) : (
            <>
              <Pause className="h-3.5 w-3.5" /> Pause Agent
            </>
          )}
        </button>

        {toast && <span className="text-xs font-medium text-indigo-600">{toast}</span>}
      </div>

      <div className="flex items-center gap-4">
        <div className="flex items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5" title="Daily Email quota (FB & Alibaba caps are tracked per browser)">
          <span className="text-[11px] font-medium text-slate-500">Email Cap</span>
          <div className="h-2 w-20 overflow-hidden rounded-full bg-slate-200">
            <div
              className={`h-full rounded-full ${quotaPct >= 90 ? "bg-rose-500" : "bg-indigo-600"}`}
              style={{ width: `${quotaPct}%` }}
            />
          </div>
          <span className="font-mono text-xs font-semibold text-slate-700">
            {stats?.emails_sent_today ?? 0}/{stats?.daily_email_limit ?? 20}
          </span>
        </div>

        <button
          onClick={() => pollNow.mutate()}
          disabled={pollNow.isPending}
          className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${pollNow.isPending ? "animate-spin" : ""}`} />
          Sync Inbox & Queue
        </button>
      </div>
    </header>
  );
};
