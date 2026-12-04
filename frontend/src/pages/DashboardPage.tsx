import React from "react";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowRight,
  CheckCircle2,
  Compass,
  Download,
  Mail,
  Package,
  ShieldCheck,
  TrendingUp,
  Warehouse,
} from "lucide-react";
import { api } from "../api/client";
import { StateBadge } from "../components/FlagBadge";

interface DashboardPageProps {
  onNavigate: (tab: string) => void;
  onSelectForwarder: (id: number) => void;
}

export const DashboardPage: React.FC<DashboardPageProps> = ({ onNavigate, onSelectForwarder }) => {
  const { data: stats } = useQuery({ queryKey: ["stats"], queryFn: api.getStats });
  const { data: forwarders = [] } = useQuery({
    queryKey: ["forwarders", "dashboard"],
    queryFn: () => api.listForwarders({ sort_by: "score" }),
  });

  const c = stats?.active_campaign;
  const byState = stats?.by_state || {};

  const funnelStages = [
    { label: "Discovered / Queued", count: (byState.DISCOVERED || 0) + (byState.CONTACT_EXTRACTED || 0) + (byState.OUTREACH_QUEUED || 0) + (byState.ASSISTED_READY || 0), color: "bg-slate-600" },
    { label: "Inquiry Sent", count: byState.INITIAL_SENT || 0, color: "bg-blue-600" },
    { label: "Following Up", count: byState.PARTIAL_QUOTE_FOLLOWUP || 0, color: "bg-amber-500" },
    { label: "Step 4: Warehouses", count: byState.REQUESTING_WAREHOUSE_DETAILS || 0, color: "bg-cyan-600" },
    { label: "Complete & Ready", count: (byState.COMPLETE_QUALIFIED || 0) + (byState.COMPLETE_FLAGGED || 0), color: "bg-emerald-600" },
  ];

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">Command Center</h1>
          <p className="mt-0.5 text-sm text-slate-500">
            Autonomous China → Philippines LCL & Airfreight procurement pipeline
          </p>
        </div>
        <div className="flex items-center gap-2.5">
          <button
            onClick={() => onNavigate("discovery")}
            className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white shadow-xs hover:bg-indigo-700"
          >
            <Compass className="h-4 w-4" /> Find Forwarders
          </button>
          <a
            href="/api/export/excel"
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-4 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            <Download className="h-4 w-4" /> Export Excel for Boss
          </a>
        </div>
      </div>

      {/* KPI Cards */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-xl border border-slate-200 bg-white p-5">
          <div className="flex items-center justify-between text-xs font-semibold text-slate-500">
            <span>TOTAL FORWARDERS</span>
            <Warehouse className="h-4 w-4 text-indigo-500" />
          </div>
          <div className="mt-2 font-mono text-3xl font-bold text-slate-900">{stats?.total_forwarders ?? 0}</div>
          <div className="mt-1 text-xs text-slate-500">Active China → PH leads</div>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-5">
          <div className="flex items-center justify-between text-xs font-semibold text-slate-500">
            <span>COMPLETE QUOTES</span>
            <CheckCircle2 className="h-4 w-4 text-emerald-500" />
          </div>
          <div className="mt-2 font-mono text-3xl font-bold text-emerald-700">{stats?.complete_count ?? 0}</div>
          <div className="mt-1 text-xs text-slate-500">Rates + CN/PH warehouses collected</div>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-5">
          <div className="flex items-center justify-between text-xs font-semibold text-slate-500">
            <span>COD ACCEPTED</span>
            <ShieldCheck className="h-4 w-4 text-cyan-600" />
          </div>
          <div className="mt-2 font-mono text-3xl font-bold text-slate-900">{stats?.cod_accepted_count ?? 0}</div>
          <div className="mt-1 text-xs text-slate-500">Delivery first before payment</div>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-5">
          <div className="flex items-center justify-between text-xs font-semibold text-slate-500">
            <span>AVG COMPLIANCE</span>
            <TrendingUp className="h-4 w-4 text-amber-500" />
          </div>
          <div className="mt-2 font-mono text-3xl font-bold text-slate-900">
            {stats?.avg_compliance_score ?? 0}
            <span className="text-sm font-normal text-slate-400">/100</span>
          </div>
          <div className="mt-1 text-xs text-slate-500">Across scored quotes</div>
        </div>
      </div>

      {/* Active Campaign Logistics Spec */}
      {c && (
        <div className="rounded-xl border border-slate-200 bg-white p-5">
          <div className="mb-3 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Package className="h-4 w-4 text-indigo-600" />
              <h2 className="text-sm font-bold text-slate-900">Active Campaign: {c.name}</h2>
            </div>
            <button
              onClick={() => onNavigate("settings")}
              className="text-xs font-semibold text-indigo-600 hover:underline"
            >
              Edit Specs →
            </button>
          </div>
          <div className="grid grid-cols-1 gap-4 text-xs md:grid-cols-3">
            <div className="rounded-lg bg-slate-50 p-3">
              <div className="font-semibold text-slate-700">Cargo Profile</div>
              <p className="mt-1 text-slate-600">
                <span className="font-medium text-slate-900">{c.product_name}</span> — {c.product_specs}
              </p>
            </div>
            <div className="rounded-lg bg-slate-50 p-3">
              <div className="font-semibold text-slate-700">China → PH Route</div>
              <p className="mt-1 text-slate-600">
                Supplier → Forwarder CN Warehouse ({c.preferred_china_hubs}) → PH Warehouse →{" "}
                <span className="font-semibold text-slate-900">{c.ph_destination_name}</span> ({c.ph_destination_address})
              </p>
            </div>
            <div className="rounded-lg bg-slate-50 p-3">
              <div className="font-semibold text-slate-700">Modes & Terms</div>
              <p className="mt-1 text-slate-600">
                {c.shipping_modes} · {c.terms_ddp ? "DDP Door-to-Door" : "Standard"} ·{" "}
                {c.terms_cod ? "COD (Delivery First) Requested" : "Standard Payment"}
              </p>
            </div>
          </div>
        </div>
      )}

      {/* Pipeline Funnel */}
      <div className="rounded-xl border border-slate-200 bg-white p-5">
        <h2 className="mb-4 text-sm font-bold text-slate-900">Automation Pipeline Funnel</h2>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
          {funnelStages.map((st) => (
            <div key={st.label} className="rounded-lg border border-slate-200 bg-slate-50 p-3.5">
              <div className="flex items-center gap-2">
                <span className={`h-2.5 w-2.5 rounded-full ${st.color}`} />
                <span className="text-xs font-medium text-slate-600">{st.label}</span>
              </div>
              <div className="mt-2 font-mono text-2xl font-bold text-slate-900">{st.count}</div>
            </div>
          ))}
        </div>
      </div>

      {/* Top Forwarders Preview */}
      <div className="rounded-xl border border-slate-200 bg-white p-5">
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-sm font-bold text-slate-900">Top Scored Forwarders</h2>
          <button
            onClick={() => onNavigate("comparison")}
            className="inline-flex items-center gap-1 text-xs font-semibold text-indigo-600 hover:underline"
          >
            Open Full Comparison Matrix <ArrowRight className="h-3.5 w-3.5" />
          </button>
        </div>
        {forwarders.length === 0 ? (
          <div className="rounded-lg border border-dashed border-slate-300 py-10 text-center text-xs text-slate-500">
            No forwarders in the pipeline yet. Go to <b>Discovery & Import</b> to run a zero-API search or add leads manually.
          </div>
        ) : (
          <div className="divide-y divide-slate-100">
            {forwarders.slice(0, 6).map((f) => (
              <div
                key={f.id}
                onClick={() => onSelectForwarder(f.id)}
                className="flex cursor-pointer flex-wrap items-center justify-between gap-3 py-3 hover:bg-slate-50 px-2 rounded-lg transition"
              >
                <div>
                  <div className="flex items-center gap-2">
                    <span className="text-sm font-semibold text-slate-900">{f.company_name}</span>
                    <StateBadge state={f.state} />
                  </div>
                  <div className="mt-0.5 flex items-center gap-3 text-xs text-slate-500">
                    {f.primary_email && (
                      <span className="inline-flex items-center gap-1 font-mono">
                        <Mail className="h-3 w-3" /> {f.primary_email}
                      </span>
                    )}
                    {f.quote?.lcl_rate_per_cbm && <span>LCL: {f.quote.lcl_rate_per_cbm}</span>}
                    {f.quote?.air_rate_per_kg && <span>Air: {f.quote.air_rate_per_kg}</span>}
                  </div>
                </div>
                <div className="font-mono text-sm font-bold text-slate-900">
                  {f.quote?.compliance_score ?? 0}
                  <span className="text-xs font-normal text-slate-400">/100</span>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};
