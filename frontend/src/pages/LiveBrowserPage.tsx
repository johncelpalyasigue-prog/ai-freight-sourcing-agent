import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  Camera,
  CheckCircle2,
  Clock,
  Globe,
  MessageSquare,
  Pause,
  Play,
  RefreshCw,
  Rocket,
  Send,
  Terminal,
  Wifi,
  WifiOff,
} from "lucide-react";
import { api } from "../api/client";
import { WaybillStrip } from "../components/WaybillStrip";

export const LiveBrowserPage: React.FC = () => {
  const qc = useQueryClient();
  const [browserMode, setBrowserMode] = useState<"facebook" | "alibaba" | "scraper">("facebook");
  const [cdpPort, setCdpPort] = useState(9222);
  const [selectedTabId, setSelectedTabId] = useState<string>("");
  const [streaming, setStreaming] = useState(true);
  const [quality, setQuality] = useState(65);
  const [streamKey, setStreamKey] = useState(Date.now());
  const [imgError, setImgError] = useState(false);
  const [runNotice, setRunNotice] = useState<string | null>(null);
  const [fbLiveSend, setFbLiveSend] = useState(false);

  const switchBrowserMode = (mode: "facebook" | "alibaba" | "scraper") => {
    setBrowserMode(mode);
    setCdpPort(mode === "scraper" ? 9224 : mode === "alibaba" ? 9223 : 9222);
    setSelectedTabId("");
    setImgError(false);
    setStreamKey(Date.now());
  };

  const { data: status, refetch: refetchStatus } = useQuery({
    queryKey: ["live-browser-status", cdpPort],
    queryFn: () => api.getLiveBrowserStatus(cdpPort),
    refetchInterval: 4000,
  });

  const { data: reports = [], refetch: refetchReports } = useQuery({
    queryKey: ["fb-subagent-reports"],
    queryFn: api.getFbSubagentReports,
    refetchInterval: 5000,
  });

  const { data: liveActivity } = useQuery({
    queryKey: ["fb-subagent-live"],
    queryFn: api.getFbSubagentLive,
    refetchInterval: 2000,
  });

  const { data: alibabaLiveActivity } = useQuery({
    queryKey: ["alibaba-live"],
    queryFn: api.getAlibabaLive,
    refetchInterval: 2000,
  });

  const { data: scheduleData } = useQuery({
    queryKey: ["hermes-schedule"],
    queryFn: api.getHermesSchedule,
    refetchInterval: 15000,
  });

  const { data: pipelineStatus, refetch: refetchPipeline } = useQuery({
    queryKey: ["pipeline-status"],
    queryFn: api.getPipelineStatus,
    refetchInterval: 4000,
  });

  const triggerPrevetter = useMutation({
    mutationFn: () => api.triggerPrevetter({ max_prep: 5, cdp_port: 9224, live: true }),
    onSuccess: () => {
      setRunNotice("Parallel Alibaba Pre-Vetter (:9224) started — refilling Ready-to-Chat buffer while :9223 chats!");
      qc.invalidateQueries({ queryKey: ["pipeline-status"] });
      qc.invalidateQueries({ queryKey: ["alibaba-live"] });
      setTimeout(() => setRunNotice(null), 6000);
    },
    onError: (e: Error) => setRunNotice(`Pre-Vetter error: ${e.message}`),
  });

  const scheduleChannel = browserMode === "scraper" ? "alibaba" : browserMode;
  const channelSchedule = (scheduleData?.jobs ?? []).filter(
    (j) => j.enabled && (j.channel === scheduleChannel || j.name === "freight-daily-learning")
  );

  const formatCountdown = (mins?: number | null) => {
    if (mins == null) return "—";
    if (mins <= 1) return "<1m";
    if (mins < 60) return `in ${mins}m`;
    const h = Math.floor(mins / 60);
    const m = mins % 60;
    return m > 0 ? `in ${h}h ${m}m` : `in ${h}h`;
  };

  const activeLiveLog =
    browserMode === "alibaba" || browserMode === "scraper"
      ? alibabaLiveActivity?.live_log
      : liveActivity?.live_log;

  const launchHarvester = useMutation({
    mutationFn: () =>
      browserMode === "alibaba" || browserMode === "scraper"
        ? api.triggerAlibabaHarvester({ max_leads: 8, live: fbLiveSend, cdp_port: 9224 })
        : api.triggerFbHarvester({ max_leads: 10, live: fbLiveSend, cdp_port: cdpPort }),
    onSuccess: () => {
      setRunNotice(
        browserMode === "alibaba" || browserMode === "scraper"
          ? "1/3 Alibaba Parallel Harvester (:9224) started — Chat :9223 stays unblocked!"
          : "1/3 FB Group Harvester (:9222) started. Leads will stream into Comparison Matrix."
      );
      qc.invalidateQueries({ queryKey: [browserMode === "facebook" ? "fb-subagent-live" : "alibaba-live"] });
      setTimeout(() => setRunNotice(null), 6000);
    },
    onError: (e: Error) => setRunNotice(`Harvester error: ${e.message}`),
  });

  const launchChatter = useMutation({
    mutationFn: () =>
      browserMode === "alibaba"
        ? api.triggerAlibabaChatter({ max_dms: 3, live: fbLiveSend, cdp_port: cdpPort })
        : api.triggerFbChatter({ max_dms: 3, live: fbLiveSend, cdp_port: cdpPort }),
    onSuccess: (r) => {
      setRunNotice(
        `2/3 ${browserMode === "alibaba" ? "Alibaba" : "FB"} Auto-Chatter started (${
          r.live ? "LIVE SEND — max 3 DMs" : "DRY-RUN preview"
        }).`
      );
      qc.invalidateQueries({ queryKey: [browserMode === "alibaba" ? "alibaba-live" : "fb-subagent-live"] });
      setTimeout(() => setRunNotice(null), 6000);
    },
    onError: (e: Error) => setRunNotice(`Chatter error: ${e.message}`),
  });

  const launchWatcher = useMutation({
    mutationFn: () =>
      browserMode === "alibaba"
        ? api.triggerAlibabaWatcher({ max_replies: 10, live: fbLiveSend, cdp_port: cdpPort })
        : api.triggerFbWatcher({ max_replies: 5, live: fbLiveSend, cdp_port: cdpPort }),
    onSuccess: (r) => {
      setRunNotice(
        `3/3 ${browserMode === "alibaba" ? "Alibaba TradeManager" : "FB Messenger"} Reply Watcher started (${
          r.live ? "LIVE auto Step 4" : "DRY-RUN read & parse"
        }).`
      );
      qc.invalidateQueries({ queryKey: [browserMode === "alibaba" ? "alibaba-live" : "fb-subagent-live"] });
      setTimeout(() => setRunNotice(null), 6000);
    },
    onError: (e: Error) => setRunNotice(`Watcher error: ${e.message}`),
  });

  const activeTab =
    status?.tabs.find((t) => t.id === selectedTabId) || status?.active_tab || null;

  const tabParam = activeTab?.id ? `&tab_id=${encodeURIComponent(activeTab.id)}` : "";
  const mediaUrl = status?.connected
    ? streaming
      ? `/api/discovery/live-browser/stream?cdp_port=${cdpPort}${tabParam}&quality=${quality}&k=${streamKey}`
      : `/api/discovery/live-browser/screenshot?cdp_port=${cdpPort}${tabParam}&k=${streamKey}`
    : null;

  const reconnect = () => {
    setImgError(false);
    setStreamKey(Date.now());
    refetchStatus();
    refetchReports();
  };

  return (
    <div className="space-y-5 manifest-reveal">
      {/* Header */}
      <div className="flex flex-wrap items-end justify-between gap-3 border-b border-rule pb-4">
        <div>
          <div className="manifest-kicker">03 · DUAL CHROME CDP TELEMETRY</div>
          <h1 className="manifest-title mt-1">Live Browser Deck</h1>
          <p className="mt-1 max-w-[65ch] text-xs leading-relaxed text-ink-muted">
            Read-only MJPEG Chrome CDP screencast with manual harvester, chatter, and reply watcher triggers.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-sm border border-rule bg-recessed p-0.5 font-mono text-[11px] font-semibold">
            <button
              onClick={() => switchBrowserMode("facebook")}
              className={`min-h-[32px] rounded-sm px-3 py-1 transition ${
                browserMode === "facebook" ? "bg-hull text-white" : "text-ink-muted hover:text-hull"
              }`}
            >
              FB :9222
            </button>
            <button
              onClick={() => switchBrowserMode("alibaba")}
              className={`min-h-[32px] rounded-sm px-3 py-1 transition ${
                browserMode === "alibaba" ? "bg-harbor text-white" : "text-ink-muted hover:text-hull"
              }`}
            >
              ALIBABA CHAT :9223
            </button>
            <button
              onClick={() => switchBrowserMode("scraper")}
              className={`min-h-[32px] rounded-sm px-3 py-1 transition ${
                browserMode === "scraper" ? "bg-[#0F766E] text-white" : "text-ink-muted hover:text-hull"
              }`}
            >
              SCRAPER :9224
            </button>
          </div>

          {status?.connected ? (
            <span className="inline-flex items-center gap-1.5 rounded-sm border border-[#B7DFC9] bg-[#ECF7F1] px-2.5 py-1.5 font-mono text-[11px] font-semibold text-[#157347]">
              <Wifi className="h-3.5 w-3.5" strokeWidth={1.75} /> CDP CONNECTED :{cdpPort}
            </span>
          ) : (
            <span className="inline-flex items-center gap-1.5 rounded-sm border border-[#F5B8B4] bg-[#FEF2F2] px-2.5 py-1.5 font-mono text-[11px] font-semibold text-[#B42318]">
              <WifiOff className="h-3.5 w-3.5" strokeWidth={1.75} /> CDP OFFLINE :{cdpPort}
            </span>
          )}
        </div>
      </div>

      {/* Parallel Alibaba Pipeline Status Bar (:9224 Scraper <-> READY_TO_CHAT <-> :9223 Chat) */}
      {pipelineStatus && (
        <section className="manifest-panel flex flex-wrap items-center justify-between gap-3 px-4 py-3">
          <div className="flex flex-wrap items-center gap-3 text-xs">
            <div className="flex items-center gap-1.5 font-mono">
              <span
                className={`h-2 w-2 rounded-full ${
                  pipelineStatus.scraper_cdp_ok ? "bg-[#157347]" : "bg-[#B42318]"
                }`}
              />
              <span className="font-semibold text-hull">SCRAPER :9224</span>
              <span className="text-ink-muted">
                {pipelineStatus.scraper_pause_until
                  ? "PAUSED (CAPTCHA)"
                  : pipelineStatus.scraper_owner?.job
                    ? `BUSY (${pipelineStatus.scraper_owner.job})`
                    : pipelineStatus.scraper_cdp_ok
                      ? "READY"
                      : "OFFLINE"}
              </span>
            </div>

            <span className="text-rule">|</span>

            <div className="flex items-center gap-2 font-mono">
              <span className="font-semibold text-hull">READY-TO-CHAT QUEUE:</span>
              <span
                className={`rounded-sm px-2 py-0.5 text-[11px] font-bold ${
                  pipelineStatus.needs_refill
                    ? "bg-[#FEF3C7] text-[#B45309]"
                    : "bg-[#ECF7F1] text-[#157347]"
                }`}
              >
                {pipelineStatus.alibaba_ready_to_chat_count} / {pipelineStatus.buffer_min}–{pipelineStatus.buffer_max}
              </span>
              <span className="text-[11px] text-ink-muted">
                (Air {pipelineStatus.alibaba_ready_air_count} · LCL {pipelineStatus.alibaba_ready_lcl_count} · Unvetted {pipelineStatus.alibaba_unvetted_count})
              </span>
            </div>

            <span className="text-rule">|</span>

            <div className="flex items-center gap-1.5 font-mono">
              <span
                className={`h-2 w-2 rounded-full ${
                  pipelineStatus.alibaba_cdp_ok ? "bg-[#157347]" : "bg-[#B42318]"
                }`}
              />
              <span className="font-semibold text-hull">CHAT :9223</span>
              <span className="text-ink-muted">
                {pipelineStatus.alibaba_chat_owner?.job
                  ? `BUSY (${pipelineStatus.alibaba_chat_owner.job})`
                  : pipelineStatus.alibaba_cdp_ok
                    ? "READY"
                    : "OFFLINE"}
              </span>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button
              onClick={() => triggerPrevetter.mutate()}
              disabled={!pipelineStatus.scraper_cdp_ok || triggerPrevetter.isPending}
              className="manifest-btn-primary text-xs"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${triggerPrevetter.isPending ? "animate-spin" : ""}`} />
              Refill Ready Queue Now
            </button>
            <button
              onClick={() => refetchPipeline()}
              className="manifest-btn-secondary px-2.5 text-xs"
              title="Refresh pipeline status"
            >
              <RefreshCw className="h-3.5 w-3.5" />
            </button>
          </div>
        </section>
      )}

      {/* Controls Strip */}
      <section className="manifest-panel overflow-hidden">
        <WaybillStrip
          index="WB-03"
          origin={
            browserMode === "scraper"
              ? "SCRAPER :9224"
              : browserMode === "alibaba"
                ? "ALIBABA :9223"
                : "FACEBOOK :9222"
          }
          destination="CDP STREAM"
          modeTag={fbLiveSend ? "LIVE SEND ON" : "DRY-RUN"}
          rightMeta={<span>QUALITY {quality}%</span>}
        />

        <div className="flex flex-wrap items-center justify-between gap-3 p-3.5">
          <div className="flex flex-wrap items-center gap-2">
            <button
              onClick={() => launchHarvester.mutate()}
              disabled={!status?.connected || launchHarvester.isPending}
              className="manifest-btn-primary"
            >
              <Rocket className="h-3.5 w-3.5" strokeWidth={1.75} />
              {browserMode === "alibaba" ? "1. Harvest Alibaba" : "1. Harvest FB"}
            </button>

            <button
              onClick={() => launchChatter.mutate()}
              disabled={!status?.connected || launchChatter.isPending}
              className="manifest-btn-dark"
            >
              <Send className="h-3.5 w-3.5" strokeWidth={1.75} />
              {browserMode === "alibaba" ? "2. Auto-Chat Alibaba" : "2. Auto-Chat FB"}
            </button>

            <button
              onClick={() => launchWatcher.mutate()}
              disabled={!status?.connected || launchWatcher.isPending}
              className="manifest-btn-secondary"
            >
              <MessageSquare className="h-3.5 w-3.5" strokeWidth={1.75} />
              {browserMode === "alibaba" ? "3. Watch Alibaba" : "3. Watch Replies"}
            </button>

            <label className="inline-flex min-h-[36px] cursor-pointer items-center gap-1.5 rounded-md border border-rule bg-paper px-3 text-xs font-semibold">
              <input
                type="checkbox"
                checked={fbLiveSend}
                onChange={(e) => setFbLiveSend(e.target.checked)}
                className="h-3.5 w-3.5 rounded-sm border-rule accent-[#B42318]"
              />
              <span className={fbLiveSend ? "font-mono text-[#B42318]" : "font-mono text-ink-muted"}>
                {fbLiveSend ? "LIVE SEND ON" : "DRY-RUN"}
              </span>
            </label>

            <button
              onClick={() => {
                setStreaming((s) => !s);
                setImgError(false);
                setStreamKey(Date.now());
              }}
              className="manifest-btn-secondary"
            >
              {streaming ? (
                <>
                  <Pause className="h-3.5 w-3.5" strokeWidth={1.75} /> Pause Stream
                </>
              ) : (
                <>
                  <Play className="h-3.5 w-3.5" strokeWidth={1.75} /> Resume Stream
                </>
              )}
            </button>

            <button onClick={reconnect} className="manifest-btn-secondary">
              <Camera className="h-3.5 w-3.5" strokeWidth={1.75} /> Reconnect
            </button>

            <select
              value={quality}
              onChange={(e) => {
                setQuality(Number(e.target.value));
                setStreamKey(Date.now());
              }}
              aria-label="Stream quality"
              className="manifest-input !w-auto font-mono !py-1.5"
            >
              <option value={50}>50% Fast</option>
              <option value={65}>65% Smooth</option>
              <option value={80}>80% Sharp</option>
            </select>

            <div className="flex items-center gap-1.5 text-xs">
              <span className="font-mono text-[10px] font-semibold uppercase text-ink-muted">PORT</span>
              <input
                type="number"
                value={cdpPort}
                onChange={(e) => {
                  setCdpPort(Number(e.target.value) || 9222);
                  setStreamKey(Date.now());
                }}
                aria-label="CDP Port"
                className="manifest-input !w-20 font-mono !py-1.5"
              />
            </div>
          </div>

          {status?.tabs && status.tabs.length > 0 && (
            <select
              value={activeTab?.id || ""}
              onChange={(e) => {
                setSelectedTabId(e.target.value);
                setImgError(false);
                setStreamKey(Date.now());
              }}
              aria-label="Active Chrome tab"
              className="manifest-input max-w-xs truncate !py-1.5 font-mono"
            >
              {status.tabs.map((tab) => (
                <option key={tab.id} value={tab.id}>
                  {tab.title.slice(0, 50)}
                </option>
              ))}
            </select>
          )}
        </div>
      </section>

      {runNotice && (
        <div className="rounded-md border border-harbor-border bg-harbor-tint px-4 py-2.5 text-xs font-medium text-harbor">
          {runNotice}
        </div>
      )}

      {/* Main 8/4 Deck */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        {/* Live Viewport */}
        <div className="overflow-hidden rounded-md border border-hull bg-hull lg:col-span-8">
          <div className="flex items-center justify-between border-b border-white/10 bg-deck px-4 py-2.5 text-xs text-[#C7CDD4]">
            <div className="flex min-w-0 items-center gap-2">
              <span
                className={`h-2 w-2 shrink-0 rounded-full ${
                  status?.connected && streaming ? "bg-[#2FA86E]" : "bg-[#6C757D]"
                }`}
              />
              <Globe className="h-3.5 w-3.5 shrink-0 text-[#8E96A0]" strokeWidth={1.75} />
              <span className="truncate font-mono text-[11px] text-[#E3E7EB]">
                {activeTab?.url || "Waiting for Chrome CDP connection..."}
              </span>
            </div>
            <span className="ml-2 shrink-0 rounded-sm border border-white/10 bg-hull px-2 py-0.5 font-mono text-[10px] font-semibold text-[#5FC4C4]">
              {streaming && status?.connected ? "LIVE · CDP" : "PAUSED"}
            </span>
          </div>

          <div className="flex min-h-[460px] items-center justify-center bg-hull p-2">
            {!status?.connected ? (
              <div className="max-w-md space-y-2 p-8 text-center">
                <WifiOff className="mx-auto h-8 w-8 text-[#7A828C]" strokeWidth={1.5} />
                <div className="text-sm font-semibold text-white">Chrome CDP Port {cdpPort} Offline</div>
                <p className="text-xs leading-relaxed text-[#9AA3AC]">
                  Launch{" "}
                  <code className="rounded-sm bg-deck px-1.5 py-0.5 font-mono text-[#5FC4C4]">
                    {browserMode === "alibaba" ? "launch_alibaba_browser.bat" : "launch_fb_browser.bat"}
                  </code>{" "}
                  in the workspace folder to attach the dedicated {browserMode === "alibaba" ? "Alibaba" : "Facebook"} Chrome profile on port {cdpPort}.
                </p>
              </div>
            ) : imgError ? (
              <div className="space-y-3 p-8 text-center">
                <div className="font-mono text-xs text-[#F0D48A]">
                  Stream interrupted (tab navigated or reloaded).
                </div>
                <button onClick={reconnect} className="manifest-btn-primary">
                  Reconnect Live Stream
                </button>
              </div>
            ) : mediaUrl ? (
              <img
                key={mediaUrl}
                src={mediaUrl}
                alt="Live Chrome CDP Screencast"
                onError={() => setImgError(true)}
                className="max-h-[660px] w-full rounded-sm border border-white/10 object-contain"
              />
            ) : null}
          </div>
        </div>

        {/* Right Telemetry Stack */}
        <div className="flex flex-col gap-4 lg:col-span-4">
          {/* Live Log Terminal */}
          <div className="overflow-hidden rounded-md border border-hull bg-hull text-[#D5D9DE]">
            <div className="flex items-center justify-between border-b border-white/10 bg-deck px-4 py-2.5">
              <div className="flex items-center gap-2 text-xs font-semibold text-white">
                <Terminal className="h-3.5 w-3.5 text-[#5FC4C4]" strokeWidth={1.75} />
                {browserMode === "alibaba" ? "Alibaba (:9223) Stream" : "Facebook (:9222) Stream"}
              </div>
              <span className="font-mono text-[10px] text-[#8E96A0]">2S POLL</span>
            </div>
            <div className="max-h-[210px] space-y-1 overflow-y-auto p-3 font-mono text-[11px] leading-relaxed text-[#9ED6BD]">
              {activeLiveLog && activeLiveLog.length > 0 ? (
                activeLiveLog.slice(-14).map((line, i) => (
                  <div key={i} className="break-words">
                    {line}
                  </div>
                ))
              ) : (
                <div className="text-[#8E96A0]">
                  Trigger a harvester, chatter, or watcher job above to stream live output here.
                </div>
              )}
            </div>
          </div>

          {/* Autopilot Schedule */}
          <div className="manifest-panel overflow-hidden">
            <div className="flex items-center justify-between border-b border-rule px-4 py-2.5">
              <div className="flex items-center gap-2 text-xs font-semibold text-hull">
                <Clock className="h-3.5 w-3.5 text-harbor" strokeWidth={1.75} />
                {browserMode === "alibaba" ? "Alibaba Autopilot Schedule" : "Facebook Autopilot Schedule"}
              </div>
              <span className="rounded-sm border border-harbor-border bg-harbor-tint px-1.5 py-0.5 font-mono text-[10px] font-semibold text-harbor">
                JITTER ON
              </span>
            </div>
            <div className="divide-y divide-rule">
              {channelSchedule.length > 0 ? (
                channelSchedule.map((job) => (
                  <div key={job.name} className="flex items-start justify-between gap-2 px-4 py-2.5 text-xs">
                    <div className="min-w-0">
                      <div className="font-semibold text-hull">{job.label}</div>
                      <div className="mt-0.5 text-[11px] text-ink-muted">{job.cadence}</div>
                      <div className="mt-0.5 font-mono text-[10px] text-ink-subtle">
                        LAST {job.last_display} ({job.last_status})
                      </div>
                    </div>
                    <div className="shrink-0 text-right">
                      <div className="font-mono text-xs font-semibold text-harbor">{job.next_display}</div>
                      <div className="mt-0.5 rounded-sm border border-rule bg-paper px-1.5 py-0.5 font-mono text-[10px] font-semibold text-hull">
                        {formatCountdown(job.mins_until)}
                      </div>
                    </div>
                  </div>
                ))
              ) : (
                <div className="space-y-2 p-4">
                  <div className="h-4 w-48 animate-pulse rounded-sm bg-recessed" />
                  <div className="h-3 w-32 animate-pulse rounded-sm bg-recessed" />
                </div>
              )}
            </div>
          </div>

          {/* Sub-Agent Run Reports */}
          <div className="manifest-panel flex flex-1 flex-col overflow-hidden">
            <div className="flex items-center justify-between border-b border-rule px-4 py-2.5">
              <h2 className="text-xs font-semibold text-hull">Sub-Agent Run History</h2>
              <button
                onClick={() => refetchReports()}
                className="rounded-sm p-1 text-ink-subtle hover:bg-recessed hover:text-hull"
                title="Refresh reports"
                aria-label="Refresh reports"
              >
                <RefreshCw className="h-3.5 w-3.5" strokeWidth={1.75} />
              </button>
            </div>
            <div className="max-h-[340px] flex-1 divide-y divide-rule overflow-y-auto">
              {reports.length === 0 ? (
                <div className="p-5 text-xs text-ink-muted">
                  No sub-agent run reports logged yet. Trigger a run from the controls above or via{" "}
                  <code className="font-mono text-harbor">hermes -p freight-automation</code>.
                </div>
              ) : (
                reports.map((r) => (
                  <div key={r.run_id} className="space-y-1.5 p-3.5 text-xs">
                    <div className="flex items-center justify-between gap-2">
                      <span className="truncate font-mono text-[11px] font-semibold text-hull">{r.run_id}</span>
                      {r.checkpoint_hit ? (
                        <span className="inline-flex items-center gap-1 rounded-sm border border-[#F5B8B4] bg-[#FEF2F2] px-1.5 py-0.5 font-mono text-[10px] font-semibold text-[#B42318]">
                          <AlertTriangle className="h-3 w-3" strokeWidth={1.75} /> CHECKPOINT
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1 rounded-sm border border-[#B7DFC9] bg-[#ECF7F1] px-1.5 py-0.5 font-mono text-[10px] font-semibold text-[#157347]">
                          <CheckCircle2 className="h-3 w-3" strokeWidth={1.75} /> {(r.status || "done").toUpperCase()}
                        </span>
                      )}
                    </div>
                    <div className="flex flex-wrap gap-1.5 font-mono text-[10px] text-ink-muted">
                      <span className="rounded-sm border border-rule bg-paper px-1.5 py-0.5">
                        {r.dry_run ? "DRY-RUN" : "LIVE"}
                      </span>
                      <span className="rounded-sm border border-rule bg-paper px-1.5 py-0.5">
                        LEADS {r.forwarders_saved ?? 0}
                      </span>
                      <span className="rounded-sm border border-rule bg-paper px-1.5 py-0.5">
                        MSGS {r.messages_drafted_or_sent ?? 0}
                      </span>
                    </div>
                    {r.findings && r.findings.length > 0 && (
                      <ul className="list-disc space-y-0.5 pl-4 text-[11px] text-ink-muted">
                        {r.findings.slice(0, 3).map((f, idx) => (
                          <li key={idx}>{f}</li>
                        ))}
                      </ul>
                    )}
                    {r.received_at && (
                      <div className="font-mono text-[10px] text-ink-subtle">
                        {new Date(r.received_at).toLocaleString()}
                      </div>
                    )}
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
