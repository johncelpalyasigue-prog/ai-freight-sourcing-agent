import React from "react";

interface FlagBadgeProps {
  flag?: string;
  label?: string;
  size?: "sm" | "md";
}

const FLAG_STYLES: Record<string, string> = {
  green: "bg-emerald-50 text-emerald-700 border-emerald-200",
  yes: "bg-emerald-50 text-emerald-700 border-emerald-200",
  yellow: "bg-amber-50 text-amber-800 border-amber-200",
  paid: "bg-amber-50 text-amber-800 border-amber-200",
  partial: "bg-amber-50 text-amber-800 border-amber-200",
  negotiable: "bg-amber-50 text-amber-800 border-amber-200",
  red: "bg-rose-50 text-rose-700 border-rose-200",
  no: "bg-rose-50 text-rose-700 border-rose-200",
  missing: "bg-slate-100 text-slate-500 border-slate-200",
  unknown: "bg-slate-100 text-slate-500 border-slate-200",
};

const DOT_STYLES: Record<string, string> = {
  green: "bg-emerald-500",
  yes: "bg-emerald-500",
  yellow: "bg-amber-500",
  paid: "bg-amber-500",
  partial: "bg-amber-500",
  negotiable: "bg-amber-500",
  red: "bg-rose-500",
  no: "bg-rose-500",
  missing: "bg-slate-400",
  unknown: "bg-slate-400",
};

export const FlagBadge: React.FC<FlagBadgeProps> = ({ flag = "unknown", label, size = "sm" }) => {
  const key = (flag || "unknown").toLowerCase();
  const style = FLAG_STYLES[key] || FLAG_STYLES.unknown;
  const dot = DOT_STYLES[key] || DOT_STYLES.unknown;
  const display = label ?? (key === "unknown" || key === "missing" ? "Pending" : key.toUpperCase());

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border font-medium ${style} ${
        size === "sm" ? "px-2 py-0.5 text-[11px]" : "px-2.5 py-1 text-xs"
      }`}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${dot}`} />
      {display}
    </span>
  );
};

export const StateBadge: React.FC<{ state: string }> = ({ state }) => {
  const map: Record<string, { label: string; cls: string }> = {
    DISCOVERED: { label: "Discovered", cls: "bg-slate-100 text-slate-700 border-slate-200" },
    CONTACT_EXTRACTED: { label: "Contact Ready", cls: "bg-sky-50 text-sky-700 border-sky-200" },
    OUTREACH_QUEUED: { label: "Queued", cls: "bg-indigo-50 text-indigo-700 border-indigo-200" },
    ASSISTED_READY: { label: "Assisted (WA/WX)", cls: "bg-purple-50 text-purple-700 border-purple-200" },
    INITIAL_SENT: { label: "Inquiry Sent", cls: "bg-blue-50 text-blue-700 border-blue-200" },
    PARTIAL_QUOTE_FOLLOWUP: { label: "Following Up", cls: "bg-amber-50 text-amber-800 border-amber-200" },
    REQUESTING_WAREHOUSE_DETAILS: { label: "Step 4: Warehouses", cls: "bg-cyan-50 text-cyan-800 border-cyan-200" },
    COMPLETE_QUALIFIED: { label: "Qualified", cls: "bg-emerald-50 text-emerald-700 border-emerald-200" },
    COMPLETE_FLAGGED: { label: "Complete (Flagged)", cls: "bg-amber-50 text-amber-800 border-amber-300" },
    UNRESPONSIVE: { label: "Unresponsive", cls: "bg-slate-200 text-slate-600 border-slate-300" },
    DISQUALIFIED_HARD: { label: "Disqualified", cls: "bg-rose-50 text-rose-700 border-rose-200" },
  };
  const item = map[state] || { label: state, cls: "bg-slate-100 text-slate-700 border-slate-200" };
  return (
    <span className={`inline-flex items-center rounded-md border px-2 py-0.5 text-[11px] font-semibold ${item.cls}`}>
      {item.label}
    </span>
  );
};
