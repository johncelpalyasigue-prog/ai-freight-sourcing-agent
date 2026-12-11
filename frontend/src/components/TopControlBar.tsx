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
      qc.invalidateQueries({ queryKey: ["settings"] });
    },
    onError: (e: Error) => setErrorMsg(e.message),
  });

  const switchChannelMode = useMutation({
    mutationFn: (mode: "both" | "fb_only" | "alibaba_only" | "paused") => api.setChannelMode(mode),
    onSuccess: (res) => {
      setErrorMsg(null);
      qc.invalidateQueries({ queryKey: ["stats"] });
      qc.invalidateQueries({ queryKey: ["settings"] });
      const labels: Record<string, string> = {
        both: "Both FB & Alibaba active",
        fb_only: "Facebook Agent ONLY active",
        alibaba_only: "Alibaba Agent ONLY active",
        paused: "Autopilot paused",
      };
      setToast(labels[res.channel_mode] || res.channel_mode);
      setTimeout(() => setToast(null), 3500);
    },
    onError: (e: Error) => setErrorMsg(e.message),
  });

  const activeMode =
    stats?.channel_mode ??
    (stats?.automation_paused
      ? "paused"
      : stats?.fb_enabled === false && stats?.alibaba_enabled !== false
      ? "alibaba_only"
      : stats?.alibaba_enabled === false && stats?.fb_enabled !== false
      ? "fb_only"
      : "both");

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
          <div
            className="inline-flex items-center rounded-sm border border-rule bg-paper p-0.5"
            role="group"
            aria-label="Channel automation mode"
          >
            {(
              [
                { id: "both", label: "FB + ALI", activeCls: "bg-[#ECF7F1] text-[#157347] border-[#B7DFC9]" },
                { id: "fb_only", label: "FB ONLY", activeCls: "bg-[#EFF6FF] text-[#1D4ED8] border-[#BFDBFE]" },
                { id: "alibaba_only", label: "ALIBABA ONLY", activeCls: "bg-[#FFF7ED] text-[#C2410C] border-[#FED7AA]" },
                { id: "paused", label: "PAUSED", activeCls: "bg-[#FEF2F2] text-[#B42318] border-[#F5B8B4]" },
              ] as const
            ).map((opt) => {
              const isSelected = activeMode === opt.id;
              return (
                <button
                  key={opt.id}
                  onClick={() => switchChannelMode.mutate(opt.id)}
                  disabled={switchChannelMode.isPending}
                  className={`inline-flex min-h-[28px] items-center gap-1 rounded-sm border px-2 py-0.5 font-mono text-[10px] font-semibold tracking-wide transition-colors ${
                    isSelected
                      ? opt.activeCls
                      : "border-transparent text-ink-muted hover:text-hull"
                  }`}
                >
                  {isSelected && (
                    <span
                      className={`h-1.5 w-1.5 rounded-full ${
                        opt.id === "paused"
                          ? "bg-[#B42318]"
                          : opt.id === "fb_only"
                          ? "bg-[#1D4ED8]"
                          : opt.id === "alibaba_only"
                          ? "bg-[#C2410C]"
                          : "bg-[#157347]"
                      }`}
                    />
                  )}
                  {opt.label}
                </button>
              );
            })}
          </div>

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
