import React, { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { FlaskConical, Pause, Play, RefreshCw, ShieldCheck } from "lucide-react";
import { api, DashboardStats } from "../api/client";

interface TopControlBarProps {
  stats?: DashboardStats;
}

export const TopControlBar: React.FC<TopControlBarProps> = ({ stats }) => {
  const qc = useQueryClient();
  const [toast, setToast] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const togglePause = useMutation({
    mutationFn: () => (stats?.automation_paused ? api.resumeScheduler() : api.pauseScheduler()),
    onSuccess: () => {
      setErrorMsg(null);
      qc.invalidateQueries({ queryKey: ["stats"] });
    },
    onError: (e: Error) => setErrorMsg(e.message),
  });

  const toggleDryRun = useMutation({
    mutationFn: () => api.updateSettings({ dry_run_mode: !stats?.dry_run_mode }),
    onSuccess: () => {
      setErrorMsg(null);
      qc.invalidateQueries({ queryKey: ["stats"] });
      qc.invalidateQueries({ queryKey: ["settings"] });
    },
    onError: (e: Error) => setErrorMsg(e.message),
  });

  const pollNow = useMutation({
    mutationFn: () => api.pollNow(),
    onSuccess: (res) => {
      setErrorMsg(null);
      qc.invalidateQueries();
      setToast(`Synced ${res.replies_processed} replies · ${res.outreach_sent} sent · ${res.followups_sent} follow-ups`);
      setTimeout(() => setToast(null), 4000);
    },
    onError: (e: Error) => setErrorMsg(`Sync failed: ${e.message}`),
  });

  const quotaPct = stats
    ? Math.min(100, Math.round((stats.emails_sent_today / Math.max(1, stats.daily_email_limit)) * 100))
    : 0;

  return (
    <header className="sticky top-0 z-20 border-b border-rule bg-ledger/95 backdrop-blur-sm">
      <div className="mx-auto flex max-w-[1400px] flex-wrap items-center justify-between gap-3 px-4 py-2.5 sm:px-6">
        <div className="flex flex-wrap items-center gap-2">
          <span
            className={`inline-flex items-center gap-1.5 rounded-sm border px-2.5 py-1 font-mono text-[11px] font-semibold tracking-wide ${
              stats?.automation_paused
                ? "border-[#F5B8B4] bg-[#FEF2F2] text-[#B42318]"
                : "border-[#B7DFC9] bg-[#ECF7F1] text-[#157347]"
            }`}
          >
            <span
              className={`h-1.5 w-1.5 rounded-full ${
                stats?.automation_paused ? "bg-[#B42318]" : "bg-[#157347]"
              }`}
            />
            {stats?.automation_paused ? "FB & ALIBABA · PAUSED" : "FB & ALIBABA · LIVE"}
          </span>

          <button
            onClick={() => toggleDryRun.mutate()}
            disabled={toggleDryRun.isPending}
            title="Email channel toggle — Facebook & Alibaba browsers run independently"
            className={`inline-flex min-h-[32px] items-center gap-1.5 rounded-sm border px-2.5 py-1 font-mono text-[11px] font-semibold tracking-wide transition-[transform,background-color] active:scale-[0.98] ${
              stats?.dry_run_mode
                ? "border-[#F0D48A] bg-[#FEF8E8] text-[#9A5B13] hover:bg-[#FDF1CE]"
                : "border-[#B7DFC9] bg-[#ECF7F1] text-[#157347] hover:bg-[#DFF2E7]"
            }`}
          >
            {stats?.dry_run_mode ? (
              <>
                <FlaskConical className="h-3.5 w-3.5" strokeWidth={1.75} />
                EMAIL · DRY-RUN
              </>
            ) : (
              <>
                <ShieldCheck className="h-3.5 w-3.5" strokeWidth={1.75} />
                EMAIL · LIVE
              </>
            )}
          </button>

          <button
            onClick={() => togglePause.mutate()}
            disabled={togglePause.isPending}
            className={stats?.automation_paused ? "manifest-btn-primary !min-h-[32px] !py-1" : "manifest-btn-secondary !min-h-[32px] !py-1"}
          >
            {stats?.automation_paused ? (
              <>
                <Play className="h-3.5 w-3.5" strokeWidth={1.75} /> Resume Autopilot
              </>
            ) : (
              <>
                <Pause className="h-3.5 w-3.5" strokeWidth={1.75} /> Pause Autopilot
              </>
            )}
          </button>

          {toast && (
            <span className="font-mono text-[11px] font-medium text-harbor">{toast}</span>
          )}
          {errorMsg && (
            <span className="font-mono text-[11px] font-medium text-[#B42318]">{errorMsg}</span>
          )}
        </div>

        <div className="flex items-center gap-3">
          <div
            className="hidden items-center gap-2 rounded-sm border border-rule bg-paper px-2.5 py-1 sm:flex"
            title="Daily Email quota (FB & Alibaba warm-up caps are tracked per browser)"
          >
            <span className="font-mono text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
              Email Cap
            </span>
            <div className="h-1.5 w-16 overflow-hidden rounded-sm bg-rule">
              <div
                className={`h-full transition-[width] ${quotaPct >= 90 ? "bg-[#B42318]" : "bg-harbor"}`}
                style={{ width: `${quotaPct}%` }}
              />
            </div>
            <span className="font-mono text-[11px] font-semibold text-hull">
              {stats?.emails_sent_today ?? 0}/{stats?.daily_email_limit ?? 20}
            </span>
          </div>

          <button
            onClick={() => pollNow.mutate()}
            disabled={pollNow.isPending}
            className="manifest-btn-dark !min-h-[34px] !py-1.5"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${pollNow.isPending ? "animate-spin" : ""}`} strokeWidth={1.75} />
            Sync Queue
          </button>
        </div>
      </div>
    </header>
  );
};
