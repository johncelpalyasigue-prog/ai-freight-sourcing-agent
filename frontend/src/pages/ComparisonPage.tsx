import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertCircle, AlertTriangle, Download, MailPlus, MapPin, Radio, RefreshCw, Search, Star } from "lucide-react";
import { api } from "../api/client";
import { FlagBadge, StateBadge } from "../components/FlagBadge";
import { WaybillStrip } from "../components/WaybillStrip";

interface ComparisonPageProps {
  onSelectForwarder: (id: number) => void;
}

export const ComparisonPage: React.FC<ComparisonPageProps> = ({ onSelectForwarder }) => {
  const qc = useQueryClient();
  const [search, setSearch] = useState("");
  const [stateFilter, setStateFilter] = useState("ALL");
  const [modeFilter, setModeFilter] = useState("all");
  const [contactFilter, setContactFilter] = useState<"all" | "wa_viber" | "sent_1shot">("all");
  const [sortBy, setSortBy] = useState("recent");
  const [liveRefresh, setLiveRefresh] = useState(true);
  const [banner, setBanner] = useState<string | null>(null);

  const {
    data: forwarders = [],
    isLoading,
    isError,
    refetch,
  } = useQuery({
    queryKey: ["forwarders", stateFilter, search, sortBy],
    queryFn: () => api.listForwarders({ state: stateFilter, search, sort_by: sortBy }),
    refetchInterval: liveRefresh ? 5000 : false,
  });

  const bulkQueueMut = useMutation({
    mutationFn: () => api.bulkQueueForwarders(),
    onSuccess: (res) => {
      qc.invalidateQueries({ queryKey: ["forwarders"] });
      qc.invalidateQueries({ queryKey: ["stats"] });
      setBanner(`Queued ${res.queued} Contact-Ready forwarders for autonomous email outreach.`);
      setTimeout(() => setBanner(null), 4000);
    },
    onError: (e: Error) => setBanner(`Queue error: ${e.message}`),
  });

  const filteredForwarders = forwarders.filter((f) => {
    const modeTokens = (f.service_modes || "")
      .toLowerCase()
      .split(",")
      .map((m) => m.trim())
      .filter(Boolean);
    if (modeFilter === "air" && !modeTokens.includes("air")) return false;
    if (modeFilter === "lcl" && !modeTokens.includes("lcl")) return false;
    if (modeFilter === "fcl" && !modeTokens.includes("fcl")) return false;
    if (modeFilter === "air_lcl" && !(modeTokens.includes("air") && modeTokens.includes("lcl"))) return false;
    if (modeFilter === "air_lcl_fcl") {
      if (!(modeTokens.includes("air") && modeTokens.includes("lcl") && modeTokens.includes("fcl"))) return false;
    }
    if (modeFilter === "unknown" && modeTokens.length > 0) return false;
    if (contactFilter === "wa_viber") {
      return Boolean(f.whatsapp_number || f.viber_number || (f.phone_numbers && f.phone_numbers.length > 0));
    }
    if (contactFilter === "sent_1shot") {
      return f.outreach_badge === "sent_1shot";
    }
    return true;
  });

  const renderOutreachBadge = (badge?: string) => {
    if (badge === "sent_1shot") {
      return (
        <span className="inline-flex items-center rounded-sm border border-[#B7DFC9] bg-[#ECF7F1] px-1.5 py-0.5 font-mono text-[10px] font-semibold text-[#157347]">
          SENT 1-SHOT
        </span>
      );
    }
    if (badge === "workmate_existing") {
      return (
        <span className="inline-flex items-center rounded-sm border border-[#BFD7F5] bg-[#EFF6FF] px-1.5 py-0.5 font-mono text-[10px] font-semibold text-[#1D4ED8]">
          WORKMATE EXISTING
        </span>
      );
    }
    if (badge === "wa_viber_only") {
      return (
        <span className="inline-flex items-center rounded-sm border border-[#D4C4F4] bg-[#F5F0FF] px-1.5 py-0.5 font-mono text-[10px] font-semibold text-[#5B21B6]">
          WA / VIBER READY
        </span>
      );
    }
    if (badge === "scraped_only") {
      return (
        <span className="inline-flex items-center rounded-sm border border-[#F0D48A] bg-[#FEF8E8] px-1.5 py-0.5 font-mono text-[10px] font-semibold text-[#9A5B13]">
          SCRAPED POST ONLY
        </span>
      );
    }
    return null;
  };

  return (
    <div className="space-y-5 manifest-reveal">
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-rule pb-4">
        <div>
          <div className="manifest-kicker">04 · RATE SHEET LEDGER</div>
          <h1 className="manifest-title mt-1">Quote Comparison Matrix</h1>
          <p className="mt-1 max-w-[65ch] text-xs leading-relaxed text-ink-muted">
            Side-by-side LCL/CBM, airfreight per kg, weekly sailings, DDP, COD terms, and Step 4 China/PH warehouse contacts.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={() => setLiveRefresh((v) => !v)}
            className={`inline-flex min-h-[36px] items-center gap-1.5 rounded-md border px-3 py-1.5 font-mono text-[11px] font-semibold transition active:scale-[0.98] ${
              liveRefresh
                ? "border-[#B7DFC9] bg-[#ECF7F1] text-[#157347]"
                : "border-rule bg-ledger text-ink-muted"
            }`}
          >
            <Radio className="h-3.5 w-3.5" strokeWidth={1.75} />
            {liveRefresh ? "LIVE SYNC · 5S" : "REFRESH PAUSED"}
          </button>
          <button
            onClick={() => bulkQueueMut.mutate()}
            disabled={bulkQueueMut.isPending}
            className="manifest-btn-secondary"
          >
            <MailPlus className="h-3.5 w-3.5" strokeWidth={1.75} /> Queue Contact-Ready
          </button>
          <a href="/api/export/excel" className="manifest-btn-primary">
            <Download className="h-3.5 w-3.5" strokeWidth={1.75} /> Export .xlsx
          </a>
          <a href="/api/export/csv" className="manifest-btn-secondary">
            <Download className="h-3.5 w-3.5" strokeWidth={1.75} /> CSV
          </a>
        </div>
      </div>

      {banner && (
        <div className="rounded-md border border-harbor-border bg-harbor-tint px-4 py-2.5 text-xs font-medium text-harbor">
          {banner}
        </div>
      )}

      {isError && (
        <div className="flex items-center justify-between rounded-md border border-[#F5B8B4] bg-[#FEF2F2] px-4 py-3 text-xs text-[#B42318]">
          <span className="inline-flex items-center gap-2 font-medium">
            <AlertCircle className="h-4 w-4" strokeWidth={1.75} />
            Failed to load quote comparison data.
          </span>
          <button
            onClick={() => refetch()}
            className="inline-flex items-center gap-1 rounded-sm border border-[#F5B8B4] bg-white px-2.5 py-1 font-mono text-[11px] font-semibold"
          >
            <RefreshCw className="h-3 w-3" strokeWidth={1.75} /> Retry
          </button>
        </div>
      )}

      {/* Table Manifest Container */}
      <section className="manifest-panel overflow-hidden">
        <WaybillStrip
          index="WB-04"
          origin="ALL CHANNELS"
          destination="MNL · BAESA 1106"
          modeTag="BOSS VIEW"
          rightMeta={
            <span>
              SHOWING <strong className="text-hull">{filteredForwarders.length}</strong> RECORDS
            </span>
          }
        />

        {/* Recessed Filter Bar */}
        <div className="flex flex-wrap items-end gap-3 border-b border-rule bg-paper/60 px-4 py-3">
          <div className="min-w-[220px] flex-1">
            <label htmlFor="matrix-search" className="manifest-label">
              Filter Forwarders
            </label>
            <div className="relative">
              <Search
                className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-ink-subtle"
                strokeWidth={1.75}
              />
              <input
                id="matrix-search"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Company, email, phone, or China/PH hub..."
                className="manifest-input pl-9"
              />
            </div>
          </div>
          <div className="w-full sm:w-52">
            <label htmlFor="matrix-stage" className="manifest-label">
              Pipeline Stage
            </label>
            <select
              id="matrix-stage"
              value={stateFilter}
              onChange={(e) => setStateFilter(e.target.value)}
              className="manifest-input font-medium"
            >
              <option value="ALL">All Stages</option>
              <option value="COMPLETE_QUALIFIED">Qualified (All Green)</option>
              <option value="COMPLETE_FLAGGED">Complete (Flagged)</option>
              <option value="REQUESTING_WAREHOUSE_DETAILS">Step 4: Warehouses</option>
              <option value="PARTIAL_QUOTE_FOLLOWUP">Following Up</option>
              <option value="INITIAL_SENT">Inquiry Sent</option>
              <option value="OUTREACH_QUEUED">Queued</option>
              <option value="ASSISTED_READY">Assisted (WA/WeChat)</option>
              <option value="DISQUALIFIED_HARD">Disqualified</option>
            </select>
          </div>
          <div className="w-full sm:w-44">
            <label htmlFor="matrix-sort" className="manifest-label">
              Sort Order
            </label>
            <select
              id="matrix-sort"
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value)}
              className="manifest-input font-medium"
            >
              <option value="score">Highest Score</option>
              <option value="recent">Most Recent</option>
              <option value="name">Company A–Z</option>
            </select>
          </div>
          <div className="w-full sm:w-44">
            <label htmlFor="matrix-mode" className="manifest-label">
              Service Mode
            </label>
            <select
              id="matrix-mode"
              value={modeFilter}
              onChange={(e) => setModeFilter(e.target.value)}
              className="manifest-input font-medium"
            >
              <option value="all">All Modes</option>
              <option value="air">Air</option>
              <option value="lcl">LCL</option>
              <option value="fcl">FCL</option>
              <option value="air_lcl">Air + LCL</option>
              <option value="air_lcl_fcl">Air + LCL + FCL</option>
              <option value="unknown">Unknown</option>
            </select>
          </div>
          <div className="flex items-center gap-1.5 pb-0.5">
            {(
              [
                ["all", "All"],
                ["wa_viber", "Has WA / Viber / Tel"],
                ["sent_1shot", "Sent 1-Shot Only"],
              ] as const
            ).map(([key, label]) => (
              <button
                key={key}
                onClick={() => setContactFilter(key)}
                className={`rounded-md border px-2.5 py-1.5 font-mono text-[10px] font-semibold transition ${
                  contactFilter === key
                    ? "border-harbor bg-harbor text-white"
                    : "border-rule bg-ledger text-ink-muted hover:text-hull"
                }`}
              >
                {label}
              </button>
            ))}
          </div>
        </div>

        {/* Comparison Table */}
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-rule bg-recessed/70 font-mono text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
              <tr>
                <th className="px-4 py-3">Forwarder</th>
                <th className="px-3 py-3">Score</th>
                <th className="px-3 py-3">LCL / CBM & Pro-Rata</th>
                <th className="px-3 py-3">Airfreight (Wt/Vol)</th>
                <th className="px-3 py-3">Schedule & Transit</th>
                <th className="px-3 py-3">Tape / Bonus</th>
                <th className="px-3 py-3">DDP / COD</th>
                <th className="px-4 py-3">CN & PH Warehouses (Step 4)</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-rule">
              {isLoading ? (
                [0, 1, 2, 3, 4].map((row) => (
                  <tr key={row}>
                    <td className="px-4 py-4">
                      <div className="h-4 w-44 animate-pulse rounded-sm bg-recessed" />
                      <div className="mt-2 h-3 w-32 animate-pulse rounded-sm bg-recessed" />
                    </td>
                    <td className="px-3 py-4">
                      <div className="h-5 w-10 animate-pulse rounded-sm bg-recessed" />
                    </td>
                    <td className="px-3 py-4">
                      <div className="h-4 w-20 animate-pulse rounded-sm bg-recessed" />
                    </td>
                    <td className="px-3 py-4">
                      <div className="h-4 w-20 animate-pulse rounded-sm bg-recessed" />
                    </td>
                    <td className="px-3 py-4">
                      <div className="h-4 w-24 animate-pulse rounded-sm bg-recessed" />
                    </td>
                    <td className="px-3 py-4">
                      <div className="h-4 w-16 animate-pulse rounded-sm bg-recessed" />
                    </td>
                    <td className="px-3 py-4">
                      <div className="h-4 w-16 animate-pulse rounded-sm bg-recessed" />
                    </td>
                    <td className="px-4 py-4">
                      <div className="h-4 w-36 animate-pulse rounded-sm bg-recessed" />
                    </td>
                  </tr>
                ))
              ) : filteredForwarders.length === 0 ? (
                <tr>
                  <td colSpan={8} className="px-6 py-10 text-center">
                    <div className="text-sm font-semibold text-hull">No forwarders match the current filters</div>
                    <p className="mt-1 text-xs text-ink-muted">
                      Clear your search query or switch stage filter back to All Stages.
                    </p>
                    {(search || stateFilter !== "ALL" || contactFilter !== "all" || modeFilter !== "all") && (
                      <button
                        onClick={() => {
                          setSearch("");
                          setStateFilter("ALL");
                          setContactFilter("all");
                          setModeFilter("all");
                        }}
                        className="manifest-btn-secondary mt-3"
                      >
                        Reset Filters
                      </button>
                    )}
                  </td>
                </tr>
              ) : (
                filteredForwarders.map((f) => {
                  const q = f.quote;
                  const score = q?.compliance_score ?? 0;
                  const filteredForwarders = forwarders.filter((f) => {
    if (contactFilter === "wa_viber") {
      return Boolean(f.whatsapp_number || f.viber_number || (f.phone_numbers && f.phone_numbers.length > 0));
    }
    if (contactFilter === "sent_1shot") {
      return f.outreach_badge === "sent_1shot";
    }
    return true;
  });

  const renderOutreachBadge = (badge?: string) => {
    if (badge === "sent_1shot") {
      return (
        <span className="inline-flex items-center rounded-sm border border-[#B7DFC9] bg-[#ECF7F1] px-1.5 py-0.5 font-mono text-[10px] font-semibold text-[#157347]">
          SENT 1-SHOT
        </span>
      );
    }
    if (badge === "workmate_existing") {
      return (
        <span className="inline-flex items-center rounded-sm border border-[#BFD7F5] bg-[#EFF6FF] px-1.5 py-0.5 font-mono text-[10px] font-semibold text-[#1D4ED8]">
          WORKMATE EXISTING
        </span>
      );
    }
    if (badge === "wa_viber_only") {
      return (
        <span className="inline-flex items-center rounded-sm border border-[#D4C4F4] bg-[#F5F0FF] px-1.5 py-0.5 font-mono text-[10px] font-semibold text-[#5B21B6]">
          WA / VIBER READY
        </span>
      );
    }
    if (badge === "scraped_only") {
      return (
        <span className="inline-flex items-center rounded-sm border border-[#F0D48A] bg-[#FEF8E8] px-1.5 py-0.5 font-mono text-[10px] font-semibold text-[#9A5B13]">
          SCRAPED POST ONLY
        </span>
      );
    }
    return null;
  };

  return (
                    <tr
                      key={f.id}
                      onClick={() => onSelectForwarder(f.id)}
                      className="cursor-pointer transition-colors hover:bg-harbor-tint/35"
                    >
                      <td className="px-4 py-3.5 align-top">
                        <div className="font-semibold text-hull">{f.company_name}</div>
                        <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
                          <StateBadge state={f.state} />
                          {renderOutreachBadge(f.outreach_badge)}
                          {(f.service_modes || "")
                            .toLowerCase()
                            .split(",")
                            .map((m) => m.trim())
                            .filter(Boolean)
                            .map((mode) => (
                              <span
                                key={mode}
                                className={`inline-flex items-center rounded-sm border px-1.5 py-0.5 font-mono text-[10px] font-semibold uppercase ${
                                  mode === "fcl"
                                    ? "border-[#D4C4F4] bg-[#F5F0FF] text-[#5B21B6]"
                                    : mode === "lcl"
                                      ? "border-[#B7DFC9] bg-[#ECF7F1] text-[#157347]"
                                      : "border-[#BFD7F5] bg-[#EFF6FF] text-[#1D4ED8]"
                                }`}
                              >
                                {mode}
                              </span>
                            ))}
                          {f.wa_status === "sent" && (
                            <span className="inline-flex items-center rounded-sm border border-[#B7DFC9] bg-[#ECF7F1] px-1.5 py-0.5 font-mono text-[10px] font-semibold text-[#157347]">
                              WA SENT
                            </span>
                          )}
                          {f.wa_status === "not_on_whatsapp" && (
                            <span className="inline-flex items-center rounded-sm border border-[#F5B8B4] bg-[#FEF2F2] px-1.5 py-0.5 font-mono text-[10px] font-semibold text-[#B42318]">
                              NOT ON WA
                            </span>
                          )}
                          {f.wa_status === "already_chatted" && (
                            <span className="inline-flex items-center rounded-sm border border-[#BFD7F5] bg-[#EFF6FF] px-1.5 py-0.5 font-mono text-[10px] font-semibold text-[#1D4ED8]">
                              WA EXISTING
                            </span>
                          )}
                          {f.fb_outreach_status &&
                            ["NO_MESSAGE_BUTTON", "NON_FRIEND_RESTRICTED", "PAGE_UNAVAILABLE", "NO_FB_PAGE_URL"].includes(
                              f.fb_outreach_status
                            ) && (
                              <span
                                title={f.fb_outreach_reason || f.fb_outreach_status}
                                className="inline-flex items-center rounded-sm border border-[#F5B8B4] bg-[#FEF2F2] px-1.5 py-0.5 font-mono text-[10px] font-semibold text-[#B42318]"
                              >
                                {f.fb_outreach_status === "NO_MESSAGE_BUTTON"
                                  ? "FB NO MSG BTN"
                                  : f.fb_outreach_status === "NON_FRIEND_RESTRICTED"
                                    ? "FB RESTRICTED"
                                    : f.fb_outreach_status === "PAGE_UNAVAILABLE"
                                      ? "FB DEAD LINK"
                                      : "NO FB PAGE URL"}
                              </span>
                            )}
                          {f.google_rating != null && (
                            <span className="inline-flex items-center gap-1 rounded-sm border border-[#F0D48A] bg-[#FEF8E8] px-1.5 py-0.5 font-mono text-[10px] font-semibold text-[#9A5B13]">
                              <Star className="h-2.5 w-2.5 fill-current" strokeWidth={1.75} />
                              {f.google_rating.toFixed(1)} ({f.google_reviews_count ?? 0})
                            </span>
                          )}
                          {(f.source === "serper_facebook" ||
                            f.source === "serper_fb_group" ||
                            f.source?.startsWith("fb") ||
                            f.domain === "facebook.com") && (
                            <span className="inline-flex items-center rounded-sm border border-rule bg-paper px-1.5 py-0.5 font-mono text-[10px] font-semibold text-hull">
                              FB
                            </span>
                          )}
                          {(f.source === "alibaba" ||
                            f.source === "alibaba_inbound" ||
                            f.source === "serper_alibaba" ||
                            (f.domain || "").includes("alibaba.com") ||
                            (f.website_url || "").includes("alibaba.com")) && (
                            <span className="inline-flex items-center rounded-sm border border-[#F0D48A] bg-[#FEF8E8] px-1.5 py-0.5 font-mono text-[10px] font-semibold text-[#9A5B13]">
                              {f.source === "alibaba_inbound" ? "ALIBABA RFQ" : "ALIBABA"}
                            </span>
                          )}
                          {q?.flags?.scam_risk === "red" && (
                            <span className="inline-flex items-center gap-1 rounded-sm border border-[#F5B8B4] bg-[#FEF2F2] px-1.5 py-0.5 font-mono text-[10px] font-semibold text-[#B42318]">
                              <AlertTriangle className="h-3 w-3" strokeWidth={1.75} /> OFF-PLATFORM RISK
                            </span>
                          )}
                          {q?.flags?.scam_risk === "yellow" && (
                            <span className="inline-flex items-center gap-1 rounded-sm border border-[#F0D48A] bg-[#FEF8E8] px-1.5 py-0.5 font-mono text-[10px] font-semibold text-[#9A5B13]">
                              <AlertTriangle className="h-3 w-3" strokeWidth={1.75} /> LOW-BALL RATE
                            </span>
                          )}
                        </div>
                        <div className="mt-1.5 flex flex-wrap items-center gap-1.5 font-mono text-[10px] text-ink-muted">
                          {f.whatsapp_number && (
                            <span className="rounded-sm border border-[#B7DFC9] bg-[#ECF7F1] px-1.5 py-0.5 font-semibold text-[#157347]">
                              WA {f.whatsapp_number}
                            </span>
                          )}
                          {f.viber_number && (
                            <span className="rounded-sm border border-[#D4C4F4] bg-[#F5F0FF] px-1.5 py-0.5 font-semibold text-[#5B21B6]">
                              VIBER {f.viber_number}
                            </span>
                          )}
                          {!f.whatsapp_number && !f.viber_number && f.phone_numbers?.[0] && (
                            <span className="rounded-sm border border-rule bg-paper px-1.5 py-0.5 font-semibold text-hull">
                              TEL {f.phone_numbers[0]}
                            </span>
                          )}
                          {!f.whatsapp_number && !f.viber_number && !f.phone_numbers?.[0] && (
                            <span>{f.primary_email || f.wechat_id || "No direct contact yet"}</span>
                          )}
                        </div>
                        {f.maps_address && (
                          <div
                            className="mt-0.5 flex max-w-[240px] items-center gap-1 truncate text-[10px] text-ink-subtle"
                            title={f.maps_address}
                          >
                            <MapPin className="h-3 w-3 shrink-0" strokeWidth={1.75} />
                            <span className="truncate">{f.maps_address}</span>
                          </div>
                        )}
                      </td>
                      <td className="px-3 py-3.5 align-top">
                        <div className="font-mono text-base font-semibold text-hull">{score}</div>
                        <div className="mt-1 h-1.5 w-12 overflow-hidden rounded-sm bg-recessed">
                          <div
                            className={`h-full ${
                              score >= 70 ? "bg-[#157347]" : score >= 45 ? "bg-harbor" : "bg-ink-subtle"
                            }`}
                            style={{ width: `${score}%` }}
                          />
                        </div>
                      </td>
                      <td className="px-3 py-3.5 align-top">
                        <div className="font-mono font-semibold text-hull">
                          {q?.lcl_rate_per_cbm ? `${q.lcl_currency || ""} ${q.lcl_rate_per_cbm}`.trim() : "—"}
                        </div>
                        <div className="mt-1">
                          <FlagBadge
                            flag={q?.flags?.lcl_pro_rata}
                            label={`PRO-RATA: ${(q?.lcl_pro_rata_status || "unknown").toUpperCase()}`}
                          />
                        </div>
                      </td>
                      <td className="px-3 py-3.5 align-top">
                        <div className="font-mono font-semibold text-hull">
                          {q?.air_rate_per_kg ? `${q.air_currency || ""} ${q.air_rate_per_kg}`.trim() : "—"}
                        </div>
                        {q?.air_volumetric_divisor && (
                          <div className="mt-0.5 font-mono text-[10px] text-ink-muted">
                            DIV /{q.air_volumetric_divisor}
                          </div>
                        )}
                        {(q?.fcl_20ft_rate || q?.fcl_40ft_rate || q?.fcl_40hq_rate) && (
                          <div className="mt-1 rounded-sm border border-rule bg-paper px-1.5 py-0.5 font-mono text-[10px] text-ink-muted">
                            FCL: {[q?.fcl_20ft_rate, q?.fcl_40ft_rate, q?.fcl_40hq_rate].filter(Boolean).join(" · ")}
                          </div>
                        )}
                      </td>
                      <td className="px-3 py-3.5 align-top font-mono">
                        <div className="font-medium text-hull">{q?.containers_per_week || "—"}</div>
                        <div className="mt-0.5 text-[10px] text-ink-muted">
                          SEA {q?.lcl_transit_days || "—"} · AIR {q?.air_transit_days || "—"}
                        </div>
                      </td>
                      <td className="px-3 py-3.5 align-top">
                        <div className="flex flex-col items-start gap-1">
                          <FlagBadge
                            flag={q?.flags?.fragile_tape}
                            label={`TAPE: ${(q?.fragile_tape_status || "?").toUpperCase()}`}
                          />
                          {q?.free_inspection_status && q.free_inspection_status !== "unknown" && (
                            <FlagBadge
                              flag={q?.flags?.free_inspection}
                              label={`INSP: ${q.free_inspection_status.toUpperCase()}`}
                            />
                          )}
                        </div>
                      </td>
                      <td className="px-3 py-3.5 align-top">
                        <div className="flex flex-col items-start gap-1">
                          <FlagBadge flag={q?.flags?.ddp} label={`DDP: ${(q?.ddp_to_hc_status || "?").toUpperCase()}`} />
                          <FlagBadge
                            flag={q?.flags?.cod}
                            label={`COD: ${(q?.cod_delivery_first_status || "?").toUpperCase()}`}
                          />
                        </div>
                      </td>
                      <td className="max-w-[240px] px-4 py-3.5 align-top text-[11px] text-ink-muted">
                        <div>
                          <span className="font-mono text-[10px] font-semibold text-hull">CN </span>
                          {q?.china_warehouse_address || "Pending"}
                        </div>
                        <div className="mt-1">
                          <span className="font-mono text-[10px] font-semibold text-hull">PH </span>
                          {q?.ph_warehouse_address || "Pending"}
                        </div>
                        {(q?.ph_contact_person || q?.ph_contact_number) && (
                          <div className="mt-1 font-mono text-[11px] font-semibold text-harbor">
                            {q.ph_contact_person} {q.ph_contact_number}
                          </div>
                        )}
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
};
