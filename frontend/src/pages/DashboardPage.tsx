import React from "react";
import { useQuery } from "@tanstack/react-query";
import {
  AlertCircle,
  ArrowRight,
  Compass,
  Download,
  Mail,
  Phone,
  RefreshCw,
} from "lucide-react";
import { api } from "../api/client";
import { StateBadge } from "../components/FlagBadge";
import { WaybillStrip } from "../components/WaybillStrip";

interface DashboardPageProps {
  onNavigate: (tab: string) => void;
  onSelectForwarder: (id: number) => void;
}

export const DashboardPage: React.FC<DashboardPageProps> = ({ onNavigate, onSelectForwarder }) => {
  const {
    data: stats,
    isLoading: statsLoading,
    isError: statsError,
    refetch: refetchStats,
  } = useQuery({ queryKey: ["stats"], queryFn: api.getStats });

  const {
    data: forwarders = [],
    isLoading: fwdsLoading,
    isError: fwdsError,
    refetch: refetchFwds,
  } = useQuery({
    queryKey: ["forwarders", "dashboard"],
    queryFn: () => api.listForwarders({ sort_by: "score" }),
  });

  const c = stats?.active_campaign;
  const byState = stats?.by_state || {};
  const total = Math.max(1, stats?.total_forwarders ?? 0);

  const funnelStages = [
    {
      code: "S1",
      label: "Discovered & Queued",
      count:
        (byState.DISCOVERED || 0) +
        (byState.CONTACT_EXTRACTED || 0) +
        (byState.OUTREACH_QUEUED || 0) +
        (byState.ASSISTED_READY || 0),
      bar: "bg-ink-subtle",
    },
    { code: "S2", label: "Inquiry Sent", count: byState.INITIAL_SENT || 0, bar: "bg-hull" },
    { code: "S3", label: "Partial Follow-Up", count: byState.PARTIAL_QUOTE_FOLLOWUP || 0, bar: "bg-[#B7791F]" },
    { code: "S4", label: "Step 4 · Warehouses", count: byState.REQUESTING_WAREHOUSE_DETAILS || 0, bar: "bg-harbor" },
    {
      code: "S5",
      label: "Complete & Ready",
      count: (byState.COMPLETE_QUALIFIED || 0) + (byState.COMPLETE_FLAGGED || 0),
      bar: "bg-[#157347]",
    },
  ];

  return (
    <div className="space-y-6 manifest-reveal">
      {/* Header Row — Left-aligned editorial title + direct actions */}
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-rule pb-4">
        <div>
          <div className="manifest-kicker">01 · PROCUREMENT CONTROL DESK</div>
          <h1 className="manifest-title mt-1">Command Center</h1>
          <p className="mt-1 max-w-[62ch] text-xs leading-relaxed text-ink-muted">
            China-to-Philippines LCL sea and airfreight DDP sourcing pipeline for unbranded lighting fixtures.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button onClick={() => onNavigate("discovery")} className="manifest-btn-primary">
            <Compass className="h-4 w-4" strokeWidth={1.75} /> Find Forwarders
          </button>
          <a href="/api/export/excel" className="manifest-btn-secondary">
            <Download className="h-4 w-4" strokeWidth={1.75} /> Export Excel
          </a>
        </div>
      </div>

      {/* Inline Error State */}
      {(statsError || fwdsError) && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-[#F5B8B4] bg-[#FEF2F2] px-4 py-3 text-xs text-[#B42318]">
          <span className="inline-flex items-center gap-2 font-medium">
            <AlertCircle className="h-4 w-4 shrink-0" strokeWidth={1.75} />
            Unable to load live pipeline metrics from the local backend (:8000).
          </span>
          <button
            onClick={() => {
              refetchStats();
              refetchFwds();
            }}
            className="inline-flex items-center gap-1 rounded-sm border border-[#F5B8B4] bg-white px-2.5 py-1 font-mono text-[11px] font-semibold text-[#B42318] hover:bg-[#FEF2F2]"
          >
            <RefreshCw className="h-3 w-3" strokeWidth={1.75} /> Retry
          </button>
        </div>
      )}

      {/* Asymmetric 12-Col Command Sheet: Left 7 Telemetry & Funnel Ledger | Right 5 Active Corridor Spec */}
      <section className="manifest-panel overflow-hidden">
        <WaybillStrip
          index="WB-01"
          origin="GZ · SZ · YW"
          destination="MNL · BAESA 1106"
          modeTag="DDP LCL / AIR"
          rightMeta={
            <span>
              ACTIVE PIPELINE · <strong className="text-hull">{stats?.total_forwarders ?? 0}</strong> LEADS
            </span>
          }
        />

        <div className="grid grid-cols-1 divide-y divide-rule lg:grid-cols-12 lg:divide-x lg:divide-y-0">
          {/* Left 7 Cols: Weighted KPI Strip + Stage Breakdown Ledger */}
          <div className="flex flex-col divide-y divide-rule lg:col-span-7">
            {/* Asymmetric Metrics Rail */}
            {statsLoading ? (
              <div className="grid grid-cols-2 divide-x divide-rule p-5 sm:grid-cols-4">
                {[0, 1, 2, 3].map((i) => (
                  <div key={i} className="space-y-2 px-3 first:pl-0">
                    <div className="h-3 w-20 animate-pulse rounded-sm bg-recessed" />
                    <div className="h-7 w-14 animate-pulse rounded-sm bg-recessed" />
                  </div>
                ))}
              </div>
            ) : (
              <div className="grid grid-cols-2 divide-y divide-rule sm:grid-cols-12 sm:divide-x sm:divide-y-0">
                <div className="p-5 sm:col-span-4">
                  <div className="manifest-kicker">TOTAL FORWARDERS</div>
                  <div className="mt-1.5 font-mono text-3xl font-semibold tracking-tight text-hull">
                    {stats?.total_forwarders ?? 0}
                  </div>
                  <div className="mt-1 text-[11px] text-ink-muted">Verified China → PH leads</div>
                </div>
                <div className="border-l border-rule p-5 sm:col-span-3 sm:border-l-0">
                  <div className="manifest-kicker">COMPLETE</div>
                  <div className="mt-1.5 font-mono text-2xl font-semibold text-[#157347]">
                    {stats?.complete_count ?? 0}
                  </div>
                  <div className="mt-1 text-[11px] text-ink-muted">Rates + WH ready</div>
                </div>
                <div className="p-5 sm:col-span-2">
                  <div className="manifest-kicker">COD OK</div>
                  <div className="mt-1.5 font-mono text-2xl font-semibold text-hull">
                    {stats?.cod_accepted_count ?? 0}
                  </div>
                  <div className="mt-1 text-[11px] text-ink-muted">Pay on delivery</div>
                </div>
                <div className="border-l border-rule p-5 sm:col-span-3 sm:border-l-0">
                  <div className="manifest-kicker">AVG SCORE</div>
                  <div className="mt-1.5 font-mono text-2xl font-semibold text-hull">
                    {stats?.avg_compliance_score ?? 0}
                    <span className="text-xs font-normal text-ink-subtle">/100</span>
                  </div>
                  <div className="mt-1 text-[11px] text-ink-muted">Scored quotes</div>
                </div>
              </div>
            )}

            {/* Pipeline Funnel Ledger */}
            <div className="p-5">
              <div className="mb-3 flex items-center justify-between">
                <span className="manifest-kicker">STAGE DISTRIBUTION</span>
                <button
                  onClick={() => onNavigate("comparison")}
                  className="inline-flex items-center gap-1 text-[11px] font-semibold text-harbor hover:text-harbor-hover"
                >
                  Inspect all stages <ArrowRight className="h-3 w-3" strokeWidth={1.75} />
                </button>
              </div>
              <div className="divide-y divide-rule border-t border-rule">
                {funnelStages.map((st) => {
                  const pct = Math.round((st.count / total) * 100);
                  return (
                    <div
                      key={st.code}
                      onClick={() => onNavigate("comparison")}
                      className="grid cursor-pointer grid-cols-12 items-center gap-2 py-2.5 text-xs transition-colors hover:bg-paper"
                    >
                      <span className="col-span-1 font-mono text-[10px] font-semibold text-ink-subtle">
                        {st.code}
                      </span>
                      <span className="col-span-5 font-medium text-hull">{st.label}</span>
                      <div className="col-span-4">
                        <div className="h-1.5 w-full overflow-hidden rounded-sm bg-recessed">
                          <div
                            className={`h-full ${st.bar}`}
                            style={{ width: `${Math.max(st.count > 0 ? 4 : 0, pct)}%` }}
                          />
                        </div>
                      </div>
                      <span className="col-span-2 text-right font-mono font-semibold text-hull">
                        {st.count}
                      </span>
                    </div>
                  );
                })}
              </div>
            </div>
          </div>

          {/* Right 5 Cols: Active Campaign Corridor Manifest */}
          <div className="flex flex-col justify-between bg-paper/45 p-5 lg:col-span-5">
            <div>
              <div className="flex items-center justify-between border-b border-rule pb-3">
                <div>
                  <div className="manifest-kicker">ACTIVE CORRIDOR SPEC</div>
                  <h2 className="mt-0.5 text-sm font-semibold text-hull">
                    {c?.name || "China to PH Lighting Fixtures DDP"}
                  </h2>
                </div>
                <button
                  onClick={() => onNavigate("settings")}
                  className="text-xs font-semibold text-harbor hover:underline"
                >
                  Edit Specs
                </button>
              </div>

              {c ? (
                <dl className="divide-y divide-rule text-xs">
                  <div className="py-3">
                    <dt className="manifest-kicker">CARGO PROFILE</dt>
                    <dd className="mt-1 leading-relaxed text-ink-muted">
                      <span className="font-semibold text-hull">{c.product_name}</span> — {c.product_specs}
                    </dd>
                  </div>
                  <div className="py-3">
                    <dt className="manifest-kicker">ORIGIN HUBS (CHINA)</dt>
                    <dd className="mt-1 font-mono text-[11px] text-hull">{c.preferred_china_hubs}</dd>
                  </div>
                  <div className="py-3">
                    <dt className="manifest-kicker">FINAL RECEIVING DESTINATION</dt>
                    <dd className="mt-1 leading-relaxed text-hull">
                      {c.ph_destination_name}{" "}
                      <span className="text-ink-muted">({c.ph_destination_address})</span>
                    </dd>
                  </div>
                  <div className="py-3">
                    <dt className="manifest-kicker">MODES & TERMS</dt>
                    <dd className="mt-1.5 flex flex-wrap gap-1.5 font-mono text-[10px]">
                      <span className="rounded-sm border border-rule bg-ledger px-2 py-0.5 font-semibold text-hull">
                        {c.shipping_modes}
                      </span>
                      {c.terms_ddp && (
                        <span className="rounded-sm border border-harbor-border bg-harbor-tint px-2 py-0.5 font-semibold text-harbor">
                          DDP DOOR-TO-DOOR
                        </span>
                      )}
                      {c.terms_cod && (
                        <span className="rounded-sm border border-rule bg-ledger px-2 py-0.5 font-semibold text-ink-muted">
                          COD REQUESTED
                        </span>
                      )}
                    </dd>
                  </div>
                </dl>
              ) : (
                <div className="space-y-3 py-4">
                  <div className="h-10 animate-pulse rounded-sm bg-recessed" />
                  <div className="h-10 animate-pulse rounded-sm bg-recessed" />
                </div>
              )}
            </div>

            <div className="mt-4 flex items-center justify-between border-t border-rule pt-3 font-mono text-[10px] text-ink-subtle">
              <span>DUAL BROWSER AUTOPILOT</span>
              <span>FB :9222 · ALIBABA :9223</span>
            </div>
          </div>
        </div>
      </section>

      {/* Top Scored Forwarders Manifest Ledger */}
      <section className="manifest-panel overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-rule px-5 py-3.5">
          <div>
            <div className="manifest-kicker">TOP RANKED QUOTES</div>
            <h2 className="mt-0.5 text-sm font-semibold text-hull">Highest Compliance Forwarders</h2>
          </div>
          <button
            onClick={() => onNavigate("comparison")}
            className="inline-flex items-center gap-1 text-xs font-semibold text-harbor hover:text-harbor-hover"
          >
            Open Full Comparison Matrix <ArrowRight className="h-3.5 w-3.5" strokeWidth={1.75} />
          </button>
        </div>

        {fwdsLoading ? (
          <div className="divide-y divide-rule px-5">
            {[0, 1, 2, 3].map((i) => (
              <div key={i} className="flex items-center justify-between py-3.5">
                <div className="space-y-1.5">
                  <div className="h-4 w-56 animate-pulse rounded-sm bg-recessed" />
                  <div className="h-3 w-40 animate-pulse rounded-sm bg-recessed" />
                </div>
                <div className="h-5 w-12 animate-pulse rounded-sm bg-recessed" />
              </div>
            ))}
          </div>
        ) : forwarders.length === 0 ? (
          <div className="flex flex-col items-start justify-between gap-3 p-6 sm:flex-row sm:items-center">
            <div>
              <div className="text-sm font-semibold text-hull">No forwarders in the ledger yet</div>
              <p className="mt-0.5 max-w-[55ch] text-xs text-ink-muted">
                Launch an automated Facebook/Alibaba harvest or upload a CSV lead sheet to populate your comparison matrix.
              </p>
            </div>
            <button onClick={() => onNavigate("discovery")} className="manifest-btn-primary shrink-0">
              <Compass className="h-3.5 w-3.5" strokeWidth={1.75} /> Start Discovery
            </button>
          </div>
        ) : (
          <div className="divide-y divide-rule">
            {forwarders.slice(0, 8).map((f, idx) => (
              <div
                key={f.id}
                onClick={() => onSelectForwarder(f.id)}
                className="grid cursor-pointer grid-cols-12 items-center gap-3 px-5 py-3 transition-colors hover:bg-paper"
              >
                <div className="col-span-1 hidden font-mono text-[11px] font-medium text-ink-subtle sm:block">
                  {String(idx + 1).padStart(2, "0")}
                </div>
                <div className="col-span-9 min-w-0 sm:col-span-6">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="truncate text-sm font-semibold text-hull">{f.company_name}</span>
                    <StateBadge state={f.state} />
                  </div>
                  <div className="mt-1 flex flex-wrap items-center gap-3 font-mono text-[11px] text-ink-muted">
                    {f.primary_email && (
                      <span className="inline-flex items-center gap-1">
                        <Mail className="h-3 w-3 text-ink-subtle" strokeWidth={1.75} /> {f.primary_email}
                      </span>
                    )}
                    {f.whatsapp_number && (
                      <span className="inline-flex items-center gap-1">
                        <Phone className="h-3 w-3 text-ink-subtle" strokeWidth={1.75} /> {f.whatsapp_number}
                      </span>
                    )}
                  </div>
                </div>
                <div className="col-span-3 hidden font-mono text-xs text-hull sm:block">
                  <div>
                    <span className="text-ink-subtle">LCL </span>
                    {f.quote?.lcl_rate_per_cbm
                      ? `${f.quote.lcl_currency || ""} ${f.quote.lcl_rate_per_cbm}`.trim()
                      : "—"}
                  </div>
                  <div className="mt-0.5 text-[11px] text-ink-muted">
                    <span className="text-ink-subtle">AIR </span>
                    {f.quote?.air_rate_per_kg
                      ? `${f.quote.air_currency || ""} ${f.quote.air_rate_per_kg}`.trim()
                      : "—"}
                  </div>
                </div>
                <div className="col-span-3 text-right sm:col-span-2">
                  <span className="font-mono text-base font-semibold text-hull">
                    {f.quote?.compliance_score ?? 0}
                  </span>
                  <span className="font-mono text-[11px] text-ink-subtle">/100</span>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
};
