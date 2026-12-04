import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  Camera,
  CheckCircle2,
  Clock,
  Globe,
  MessageSquare,
  MonitorPlay,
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

export const LiveBrowserPage: React.FC = () => {
  const qc = useQueryClient();
  const [browserMode, setBrowserMode] = useState<"facebook" | "alibaba">("facebook");
  const [cdpPort, setCdpPort] = useState(9222);
  const [selectedTabId, setSelectedTabId] = useState<string>("");
  const [streaming, setStreaming] = useState(true);
  const [quality, setQuality] = useState(65);
  const [streamKey, setStreamKey] = useState(Date.now());
  const [imgError, setImgError] = useState(false);
  const [runNotice, setRunNotice] = useState<string | null>(null);
  const [fbLiveSend, setFbLiveSend] = useState(false);

  const switchBrowserMode = (mode: "facebook" | "alibaba") => {
    setBrowserMode(mode);
    setCdpPort(mode === "alibaba" ? 9223 : 9222);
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

  const channelSchedule = (scheduleData?.jobs ?? []).filter(
    (j) => j.enabled && (j.channel === browserMode || j.name === "freight-daily-learning")
  );

  const formatCountdown = (mins?: number | null) => {
    if (mins == null) return "—";
    if (mins <= 1) return "now / <1m";
    if (mins < 60) return `in ${mins}m`;
    const h = Math.floor(mins / 60);
    const m = mins % 60;
    return m > 0 ? `in ${h}h ${m}m` : `in ${h}h`;
  };

  const activeLiveLog =
    browserMode === "alibaba" ? alibabaLiveActivity?.live_log : liveActivity?.live_log;

  const launchHarvester = useMutation({
    mutationFn: () =>
      browserMode === "alibaba"
        ? api.triggerAlibabaHarvester({ max_leads: 8, live: fbLiveSend, cdp_port: cdpPort })
        : api.triggerFbHarvester({ max_leads: 10, live: fbLiveSend, cdp_port: cdpPort }),
    onSuccess: () => {
      setRunNotice(
        browserMode === "alibaba"
          ? "1/3 Alibaba Supplier Harvester (:9223) started! Verified forwarders will stream into Comparison Matrix."
          : "1/3 Real-time FB Group Harvester started! Leads will stream into Comparison Matrix."
      );
      qc.invalidateQueries({ queryKey: [browserMode === "alibaba" ? "alibaba-live" : "fb-subagent-live"] });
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
        }). Watch the live stream below!`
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
    <div className="space-y-5">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <MonitorPlay className="h-6 w-6 text-indigo-600" />
            <h1 className="text-2xl font-bold tracking-tight text-slate-900">Live Browser View</h1>
          </div>
          <p className="mt-0.5 text-sm text-slate-500">
            Real-time Chrome CDP screencast stream (smooth MJPEG, read-only) — watch Hermes navigate Facebook Groups live
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-lg border border-slate-300 bg-slate-100 p-0.5 text-xs font-semibold">
            <button
              onClick={() => switchBrowserMode("facebook")}
              className={`rounded-md px-2.5 py-1 transition ${
                browserMode === "facebook"
                  ? "bg-blue-600 text-white shadow-sm"
                  : "text-slate-600 hover:text-slate-900"
              }`}
            >
              Facebook (:9222)
            </button>
            <button
              onClick={() => switchBrowserMode("alibaba")}
              className={`rounded-md px-2.5 py-1 transition ${
                browserMode === "alibaba"
                  ? "bg-orange-600 text-white shadow-sm"
                  : "text-slate-600 hover:text-slate-900"
              }`}
            >
              Alibaba (:9223)
            </button>
          </div>
          {status?.connected ? (
            <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-300 bg-emerald-50 px-3 py-1 text-xs font-semibold text-emerald-800">
              <Wifi className="h-3.5 w-3.5" /> Chrome CDP Connected (:{cdpPort})
            </span>
          ) : (
            <span className="inline-flex items-center gap-1.5 rounded-full border border-rose-300 bg-rose-50 px-3 py-1 text-xs font-semibold text-rose-700">
              <WifiOff className="h-3.5 w-3.5" /> Chrome CDP Offline (:{cdpPort})
            </span>
          )}
        </div>
      </div>

      {/* Controls Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-3.5">
        <div className="flex flex-wrap items-center gap-2.5">
          <button
            onClick={() => launchHarvester.mutate()}
            disabled={!status?.connected || launchHarvester.isPending}
            className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
          >
            <Rocket className="h-3.5 w-3.5" />
            {browserMode === "alibaba" ? "1. Harvest Alibaba" : "1. Harvest FB Groups"}
          </button>

          <button
            onClick={() => launchChatter.mutate()}
            disabled={!status?.connected || launchChatter.isPending}
            className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
          >
            <Send className="h-3.5 w-3.5" />
            {browserMode === "alibaba" ? "2. Auto-Chat Alibaba (max 3)" : "2. Auto-Chat Leads (max 3)"}
          </button>

          <button
            onClick={() => launchWatcher.mutate()}
            disabled={!status?.connected || launchWatcher.isPending}
            className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
          >
            <MessageSquare className="h-3.5 w-3.5" />
            {browserMode === "alibaba" ? "3. Watch Alibaba Replies" : "3. Watch Replies & Step 4"}
          </button>

          <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-slate-300 bg-slate-50 px-2.5 py-1.5 text-xs font-semibold text-slate-700">
            <input
              type="checkbox"
              checked={fbLiveSend}
              onChange={(e) => setFbLiveSend(e.target.checked)}
              className="rounded border-slate-300 text-rose-600"
            />
            <span className={fbLiveSend ? "text-rose-700" : "text-slate-600"}>
              {fbLiveSend ? "LIVE SEND ON" : "Dry-Run"}
            </span>
          </label>

          <button
            onClick={() => {
              setStreaming((s) => !s);
              setImgError(false);
              setStreamKey(Date.now());
            }}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-1.5 text-xs font-semibold transition ${
              streaming
                ? "bg-amber-100 text-amber-900 hover:bg-amber-200"
                : "bg-indigo-600 text-white hover:bg-indigo-700"
            }`}
          >
            {streaming ? (
              <>
                <Pause className="h-3.5 w-3.5" /> Pause Stream
              </>
            ) : (
              <>
                <Play className="h-3.5 w-3.5" /> Resume Live Stream
              </>
            )}
          </button>

          <button
            onClick={reconnect}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            <Camera className="h-3.5 w-3.5" /> Reconnect / Refresh
          </button>

          <select
            value={quality}
            onChange={(e) => {
              setQuality(Number(e.target.value));
              setStreamKey(Date.now());
            }}
            className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs font-medium text-slate-700"
          >
            <option value={50}>Quality: Fast (50%)</option>
            <option value={65}>Quality: Smooth (65%)</option>
            <option value={80}>Quality: Sharp (80%)</option>
          </select>

          <div className="flex items-center gap-1.5 text-xs">
            <span className="font-semibold text-slate-500">CDP Port:</span>
            <input
              type="number"
              value={cdpPort}
              onChange={(e) => {
                setCdpPort(Number(e.target.value) || 9222);
                setStreamKey(Date.now());
              }}
              className="w-20 rounded-lg border border-slate-300 px-2 py-1 font-mono text-xs"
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
            className="max-w-xs truncate rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs font-medium text-slate-700"
          >
            {status.tabs.map((tab) => (
              <option key={tab.id} value={tab.id}>
                {tab.title.slice(0, 50)}
              </option>
            ))}
          </select>
        )}
      </div>

      {runNotice && (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-xs font-medium text-emerald-900">
          {runNotice}
        </div>
      )}

      {/* Main Grid: Live Viewport + Hermes Sub-Agent Reports */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        {/* Live Chrome Viewport */}
        <div className="overflow-hidden rounded-xl border border-slate-200 bg-slate-950 shadow-sm lg:col-span-8">
          <div className="flex items-center justify-between border-b border-slate-800 bg-slate-900 px-4 py-2.5 text-xs text-slate-300">
            <div className="flex min-w-0 items-center gap-2">
              <span
                className={`h-2.5 w-2.5 shrink-0 rounded-full ${
                  status?.connected && streaming ? "animate-pulse bg-emerald-400" : "bg-slate-500"
                }`}
              />
              <Globe className="h-3.5 w-3.5 shrink-0 text-slate-400" />
              <span className="truncate font-mono text-[11px] text-slate-200">
                {activeTab?.url || "Waiting for Chrome CDP..."}
              </span>
            </div>
            <span className="ml-2 shrink-0 rounded bg-slate-800 px-2 py-0.5 font-mono text-[10px] font-semibold text-emerald-400">
              {streaming && status?.connected ? "LIVE STREAM (CDP)" : "PAUSED"}
            </span>
          </div>

          <div className="flex min-h-[460px] items-center justify-center bg-slate-950 p-2">
            {!status?.connected ? (
              <div className="max-w-md space-y-2 p-8 text-center">
                <WifiOff className="mx-auto h-10 w-10 text-slate-500" />
                <div className="text-sm font-bold text-white">Chrome CDP Port {cdpPort} Not Detected</div>
                <p className="text-xs text-slate-400">
                  Double-click{" "}
                  <code className="rounded bg-slate-800 px-1.5 py-0.5 text-indigo-300">
                    {browserMode === "alibaba" ? "launch_alibaba_browser.bat" : "launch_fb_browser.bat"}
                  </code>{" "}
                  in your project folder to open the dedicated {browserMode === "alibaba" ? "Alibaba" : "Facebook"} Chrome window on port {cdpPort}.
                </p>
              </div>
            ) : imgError ? (
              <div className="space-y-3 p-8 text-center">
                <div className="text-xs text-amber-300">Stream interrupted (tab navigated or reloaded).</div>
                <button
                  onClick={reconnect}
                  className="rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700"
                >
                  Reconnect Live Stream
                </button>
              </div>
            ) : mediaUrl ? (
              <img
                key={mediaUrl}
                src={mediaUrl}
                alt="Live Chrome Facebook Stream"
                onError={() => setImgError(true)}
                className="max-h-[660px] w-full rounded-lg border border-slate-800 object-contain"
              />
            ) : null}
          </div>
        </div>

        {/* Hermes Sub-Agent Activity & Reports */}
        <div className="flex flex-col gap-4 lg:col-span-4">
          {/* Real-Time Activity Log */}
          <div className="overflow-hidden rounded-xl border border-slate-200 bg-slate-950 text-slate-200">
            <div className="flex items-center justify-between border-b border-slate-800 bg-slate-900 px-4 py-2.5">
              <div className="flex items-center gap-2 text-xs font-bold text-slate-100">
                <Terminal className="h-3.5 w-3.5 text-emerald-400" />
                {browserMode === "alibaba" ? "Live Alibaba (:9223) Activity" : "Live Harvester / Sub-Agent Activity"}
              </div>
              <span className="font-mono text-[10px] text-slate-400">2s poll</span>
            </div>
            <div className="max-h-[210px] overflow-y-auto p-3 font-mono text-[11px] leading-relaxed text-emerald-300 space-y-1">
              {activeLiveLog && activeLiveLog.length > 0 ? (
                activeLiveLog.slice(-14).map((line, i) => (
                  <div key={i} className="break-words">{line}</div>
                ))
              ) : (
                <div className="text-slate-500">
                  Click &ldquo;Run FB Group Harvester (Real-Time)&rdquo; above or command Hermes to stream live steps here.
                </div>
              )}
            </div>
          </div>

          {/* Next Scheduled Moves (Live Hermes Schedule) */}
          <div className="rounded-xl border border-slate-200 bg-white">
            <div className="flex items-center justify-between border-b border-slate-200 px-4 py-2.5">
              <div className="flex items-center gap-2 text-xs font-bold text-slate-900">
                <Clock className="h-3.5 w-3.5 text-indigo-600" />
                {browserMode === "alibaba" ? "Alibaba Next Moves (Autopilot)" : "Facebook Next Moves (Autopilot)"}
              </div>
              <span className="rounded bg-indigo-50 px-1.5 py-0.5 text-[10px] font-semibold text-indigo-700">
                Fixed + Random Jitter
              </span>
            </div>
            <div className="divide-y divide-slate-100">
              {channelSchedule.length > 0 ? (
                channelSchedule.map((job) => (
                  <div key={job.name} className="flex items-start justify-between gap-2 px-3.5 py-2.5 text-xs">
                    <div className="min-w-0">
                      <div className="font-semibold text-slate-900">{job.label}</div>
                      <div className="mt-0.5 text-[11px] text-slate-500">{job.cadence}</div>
                      <div className="mt-0.5 text-[10px] text-slate-400">
                        Last run: {job.last_display} ({job.last_status})
                      </div>
                    </div>
                    <div className="shrink-0 text-right">
                      <div className="font-mono text-xs font-bold text-indigo-700">{job.next_display}</div>
                      <div className="mt-0.5 rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-slate-700">
                        {formatCountdown(job.mins_until)}
                      </div>
                    </div>
                  </div>
                ))
              ) : (
                <div className="p-3.5 text-xs text-slate-400">Loading Hermes autopilot schedule...</div>
              )}
            </div>
          </div>

          <div className="flex flex-1 flex-col rounded-xl border border-slate-200 bg-white">
          <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3">
            <h2 className="text-sm font-bold text-slate-900">Hermes FB Sub-Agent Runs</h2>
            <button
              onClick={() => refetchReports()}
              className="rounded-md p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
              title="Refresh reports"
            >
              <RefreshCw className="h-3.5 w-3.5" />
            </button>
          </div>
          <div className="flex-1 space-y-3 overflow-y-auto p-4 max-h-[400px]">
            {reports.length === 0 ? (
              <div className="rounded-lg border border-dashed border-slate-300 p-5 text-center text-xs text-slate-500">
                No Hermes Facebook sub-agent reports yet. Trigger a run from{" "}
                <code className="font-mono text-indigo-700">hermes -p freight-automation</code> and results will appear here live.
              </div>
            ) : (
              reports.map((r) => (
                <div key={r.run_id} className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <span className="truncate font-mono font-bold text-slate-800">{r.run_id}</span>
                    {r.checkpoint_hit ? (
                      <span className="inline-flex items-center gap-1 rounded-full bg-rose-100 px-2 py-0.5 text-[10px] font-bold text-rose-700">
                        <AlertTriangle className="h-3 w-3" /> Checkpoint
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-2 py-0.5 text-[10px] font-bold text-emerald-700">
                        <CheckCircle2 className="h-3 w-3" /> {r.status || "done"}
                      </span>
                    )}
                  </div>
                  <div className="flex flex-wrap gap-1.5 text-[11px]">
                    <span className="rounded bg-white px-2 py-0.5 font-mono ring-1 ring-slate-200">
                      {r.dry_run ? "DRY-RUN" : "LIVE"}
                    </span>
                    <span className="rounded bg-white px-2 py-0.5 font-mono ring-1 ring-slate-200">
                      Leads: {r.forwarders_saved ?? 0}
                    </span>
                    <span className="rounded bg-white px-2 py-0.5 font-mono ring-1 ring-slate-200">
                      Msgs: {r.messages_drafted_or_sent ?? 0}
                    </span>
                  </div>
                  {r.findings && r.findings.length > 0 && (
                    <ul className="list-disc pl-4 text-[11px] text-slate-600 space-y-0.5">
                      {r.findings.slice(0, 3).map((f, idx) => (
                        <li key={idx}>{f}</li>
                      ))}
                    </ul>
                  )}
                  {r.received_at && (
                    <div className="text-[10px] text-slate-400">{new Date(r.received_at).toLocaleString()}</div>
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
