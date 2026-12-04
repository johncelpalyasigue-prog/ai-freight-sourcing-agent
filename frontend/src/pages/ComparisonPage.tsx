import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, MailPlus, Radio, Search } from "lucide-react";
import { api } from "../api/client";
import { FlagBadge, StateBadge } from "../components/FlagBadge";

interface ComparisonPageProps {
  onSelectForwarder: (id: number) => void;
}

export const ComparisonPage: React.FC<ComparisonPageProps> = ({ onSelectForwarder }) => {
  const qc = useQueryClient();
  const [search, setSearch] = useState("");
  const [stateFilter, setStateFilter] = useState("ALL");
  const [sortBy, setSortBy] = useState("recent");
  const [liveRefresh, setLiveRefresh] = useState(true);
  const [banner, setBanner] = useState<string | null>(null);

  const { data: forwarders = [], isLoading } = useQuery({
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
  });

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">Quote Comparison Matrix (Boss View)</h1>
          <p className="mt-0.5 text-sm text-slate-500">
            Side-by-side rates, pro-rata, transit days, free inspection, fragile tape, DDP, COD flags & China/PH warehouses
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={() => setLiveRefresh((v) => !v)}
            className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-2 text-xs font-semibold ${
              liveRefresh
                ? "border-emerald-300 bg-emerald-50 text-emerald-800"
                : "border-slate-300 bg-white text-slate-600"
            }`}
          >
            <Radio className={`h-3.5 w-3.5 ${liveRefresh ? "animate-pulse" : ""}`} />
            {liveRefresh ? "Live Sync (5s)" : "Auto-Refresh Off"}
          </button>
          <button
            onClick={() => bulkQueueMut.mutate()}
            disabled={bulkQueueMut.isPending}
            className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-2 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
          >
            <MailPlus className="h-3.5 w-3.5" /> Queue Contact-Ready
          </button>
          <a
            href="/api/export/excel"
            className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-emerald-700"
          >
            <Download className="h-3.5 w-3.5" /> Export Excel (.xlsx)
          </a>
          <a
            href="/api/export/csv"
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            <Download className="h-3.5 w-3.5" /> Export CSV
          </a>
        </div>
      </div>

      {banner && (
        <div className="rounded-xl border border-indigo-200 bg-indigo-50 px-4 py-2.5 text-xs font-medium text-indigo-900">
          {banner}
        </div>
      )}

      {/* Filters */}
      <div className="flex flex-wrap items-center gap-3 rounded-xl border border-slate-200 bg-white p-3.5">
        <div className="relative flex-1 min-w-[220px]">
          <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search company, email, China/PH warehouse city..."
            className="w-full rounded-lg border border-slate-300 py-2 pl-9 pr-3 text-xs focus:border-indigo-500 focus:outline-none"
          />
        </div>
        <select
          value={stateFilter}
          onChange={(e) => setStateFilter(e.target.value)}
          className="rounded-lg border border-slate-300 px-3 py-2 text-xs font-medium text-slate-700"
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
        <select
          value={sortBy}
          onChange={(e) => setSortBy(e.target.value)}
          className="rounded-lg border border-slate-300 px-3 py-2 text-xs font-medium text-slate-700"
        >
          <option value="score">Sort: Highest Score</option>
          <option value="recent">Sort: Most Recent</option>
          <option value="name">Sort: Company A–Z</option>
        </select>
      </div>

      {/* Table */}
      <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-xs">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-200 bg-slate-50 text-[11px] font-bold uppercase tracking-wider text-slate-600">
              <tr>
                <th className="px-4 py-3">Forwarder</th>
                <th className="px-3 py-3">Score</th>
                <th className="px-3 py-3">LCL / CBM & Pro-Rata</th>
                <th className="px-3 py-3">Airfreight (Wt/Vol)</th>
                <th className="px-3 py-3">Wkly Containers & Days</th>
                <th className="px-3 py-3">Inspection / Tape</th>
                <th className="px-3 py-3">DDP / COD</th>
                <th className="px-4 py-3">CN & PH Warehouses (Step 4)</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {isLoading ? (
                <tr>
                  <td colSpan={8} className="px-4 py-10 text-center text-slate-500">
                    Loading comparison table...
                  </td>
                </tr>
              ) : forwarders.length === 0 ? (
                <tr>
                  <td colSpan={8} className="px-4 py-10 text-center text-slate-500">
                    No matching forwarders found.
                  </td>
                </tr>
              ) : (
                forwarders.map((f) => {
                  const q = f.quote;
                  return (
                    <tr
                      key={f.id}
                      onClick={() => onSelectForwarder(f.id)}
                      className="cursor-pointer transition hover:bg-indigo-50/40"
                    >
                      <td className="px-4 py-3.5 align-top">
                        <div className="font-semibold text-slate-900">{f.company_name}</div>
                        <div className="mt-1 flex flex-wrap items-center gap-1.5">
                          <StateBadge state={f.state} />
                          {f.google_rating != null && (
                            <span className="inline-flex items-center rounded-md border border-amber-200 bg-amber-50 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-amber-800">
                              ★ {f.google_rating.toFixed(1)} ({f.google_reviews_count ?? 0})
                            </span>
                          )}
                          {(f.source === "serper_facebook" || f.source === "serper_fb_group" || f.domain === "facebook.com") && (
                            <span className="inline-flex items-center rounded-md border border-blue-200 bg-blue-50 px-1.5 py-0.5 text-[10px] font-semibold text-blue-700">
                              Facebook
                            </span>
                          )}
                          {(f.source === "alibaba" ||
                            f.source === "alibaba_inbound" ||
                            f.source === "serper_alibaba" ||
                            (f.domain || "").includes("alibaba.com") ||
                            (f.website_url || "").includes("alibaba.com")) && (
                            <span className="inline-flex items-center rounded-md border border-orange-200 bg-orange-50 px-1.5 py-0.5 text-[10px] font-semibold text-orange-700">
                              {f.source === "alibaba_inbound" ? "Alibaba RFQ" : "Alibaba"}
                            </span>
                          )}
                          {q?.flags?.scam_risk === "red" && (
                            <span className="inline-flex items-center rounded-md border border-rose-300 bg-rose-50 px-1.5 py-0.5 text-[10px] font-semibold text-rose-700">
                              ⚠ Off-Platform Risk
                            </span>
                          )}
                          {q?.flags?.scam_risk === "yellow" && (
                            <span className="inline-flex items-center rounded-md border border-amber-300 bg-amber-50 px-1.5 py-0.5 text-[10px] font-semibold text-amber-800">
                              ⚠ Low-Ball Rate
                            </span>
                          )}
                        </div>
                        <div className="mt-1 font-mono text-[11px] text-slate-500">
                          {f.primary_email || f.whatsapp_number || f.phone_numbers?.[0] || f.wechat_id || "No contact"}
                        </div>
                        {f.maps_address && (
                          <div className="mt-0.5 max-w-[240px] truncate text-[10px] text-slate-400" title={f.maps_address}>
                            📍 {f.maps_address}
                          </div>
                        )}
                      </td>
                      <td className="px-3 py-3.5 align-top">
                        <div className="font-mono text-base font-bold text-slate-900">
                          {q?.compliance_score ?? 0}
                        </div>
                        <div className="mt-1 h-1.5 w-12 overflow-hidden rounded-full bg-slate-200">
                          <div
                            className={`h-full ${
                              (q?.compliance_score ?? 0) >= 80
                                ? "bg-emerald-500"
                                : (q?.compliance_score ?? 0) >= 50
                                ? "bg-amber-500"
                                : "bg-slate-400"
                            }`}
                            style={{ width: `${q?.compliance_score ?? 0}%` }}
                          />
                        </div>
                      </td>
                      <td className="px-3 py-3.5 align-top">
                        <div className="font-mono font-semibold text-slate-900">
                          {q?.lcl_rate_per_cbm || "—"}
                        </div>
                        <div className="mt-1">
                          <FlagBadge
                            flag={q?.flags?.lcl_pro_rata}
                            label={`Pro-rata: ${q?.lcl_pro_rata_status || "unknown"}`}
                          />
                        </div>
                      </td>
                      <td className="px-3 py-3.5 align-top">
                        <div className="font-mono font-semibold text-slate-900">
                          {q?.air_rate_per_kg || "—"}
                        </div>
                        {q?.air_volumetric_divisor && (
                          <div className="mt-0.5 text-[11px] text-slate-500">
                            Div: /{q.air_volumetric_divisor}
                          </div>
                        )}
                        {(q?.fcl_20ft_rate || q?.fcl_40ft_rate || q?.fcl_40hq_rate) && (
                          <div className="mt-1 rounded bg-indigo-50 px-1.5 py-0.5 font-mono text-[10px] text-indigo-800">
                            FCL: {[q?.fcl_20ft_rate, q?.fcl_40ft_rate, q?.fcl_40hq_rate].filter(Boolean).join(" · ")}
                          </div>
                        )}
                      </td>
                      <td className="px-3 py-3.5 align-top">
                        <div className="font-medium text-slate-800">{q?.containers_per_week || "—"}</div>
                        <div className="mt-0.5 text-[11px] text-slate-500">
                          Sea: {q?.lcl_transit_days || "—"} · Air: {q?.air_transit_days || "—"}
                        </div>
                      </td>
                      <td className="px-3 py-3.5 align-top">
                        <div className="flex flex-col items-start gap-1">
                          <FlagBadge
                            flag={q?.flags?.free_inspection}
                            label={`Insp: ${q?.free_inspection_status || "?"}`}
                          />
                          <FlagBadge
                            flag={q?.flags?.fragile_tape}
                            label={`Tape: ${q?.fragile_tape_status || "?"}`}
                          />
                        </div>
                      </td>
                      <td className="px-3 py-3.5 align-top">
                        <div className="flex flex-col items-start gap-1">
                          <FlagBadge flag={q?.flags?.ddp} label={`DDP: ${q?.ddp_to_hc_status || "?"}`} />
                          <FlagBadge
                            flag={q?.flags?.cod}
                            label={`COD: ${q?.cod_delivery_first_status || "?"}`}
                          />
                        </div>
                      </td>
                      <td className="max-w-[240px] px-4 py-3.5 align-top text-[11px] text-slate-600">
                        <div>
                          <span className="font-semibold text-slate-800">CN:</span>{" "}
                          {q?.china_warehouse_address || "Pending"}
                        </div>
                        <div className="mt-1">
                          <span className="font-semibold text-slate-800">PH:</span>{" "}
                          {q?.ph_warehouse_address || "Pending"}
                        </div>
                        {(q?.ph_contact_person || q?.ph_contact_number) && (
                          <div className="mt-1 font-mono text-indigo-700">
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
      </div>
    </div>
  );
};
