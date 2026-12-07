import React from "react";

interface FlagBadgeProps {
  flag?: string;
  label?: string;
  size?: "sm" | "md";
}

const FLAG_STYLES: Record<string, string> = {
  green: "bg-[#ECF7F1] text-[#157347] border-[#B7DFC9]",
  yes: "bg-[#ECF7F1] text-[#157347] border-[#B7DFC9]",
  yellow: "bg-[#FEF8E8] text-[#9A5B13] border-[#F0D48A]",
  paid: "bg-[#FEF8E8] text-[#9A5B13] border-[#F0D48A]",
  partial: "bg-[#FEF8E8] text-[#9A5B13] border-[#F0D48A]",
  negotiable: "bg-[#FEF8E8] text-[#9A5B13] border-[#F0D48A]",
  red: "bg-[#FEF2F2] text-[#B42318] border-[#F5B8B4]",
  no: "bg-[#FEF2F2] text-[#B42318] border-[#F5B8B4]",
  optional: "bg-recessed text-ink-muted border-rule",
  missing: "bg-recessed text-ink-subtle border-rule",
  unknown: "bg-recessed text-ink-subtle border-rule",
};

const DOT_STYLES: Record<string, string> = {
  green: "bg-[#157347]",
  yes: "bg-[#157347]",
  yellow: "bg-[#B7791F]",
  paid: "bg-[#B7791F]",
  partial: "bg-[#B7791F]",
  negotiable: "bg-[#B7791F]",
  red: "bg-[#B42318]",
  no: "bg-[#B42318]",
  optional: "bg-ink-subtle",
  missing: "bg-ink-subtle",
  unknown: "bg-ink-subtle",
};

export const FlagBadge: React.FC<FlagBadgeProps> = ({ flag = "unknown", label, size = "sm" }) => {
  const key = (flag || "unknown").toLowerCase();
  const style = FLAG_STYLES[key] || FLAG_STYLES.unknown;
  const dot = DOT_STYLES[key] || DOT_STYLES.unknown;
  const display = label ?? (key === "unknown" || key === "missing" ? "PENDING" : key.toUpperCase());

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-sm border font-mono font-medium tracking-tight ${style} ${
        size === "sm" ? "px-1.5 py-0.5 text-[10px]" : "px-2 py-0.5 text-[11px]"
      }`}
    >
      <span className={`h-1.5 w-1.5 shrink-0 rounded-full ${dot}`} />
      {display}
    </span>
  );
};

export const StateBadge: React.FC<{ state: string }> = ({ state }) => {
  const map: Record<string, { label: string; cls: string }> = {
    DISCOVERED: { label: "DISCOVERED", cls: "bg-recessed text-ink-muted border-rule" },
    CONTACT_EXTRACTED: { label: "CONTACT READY", cls: "bg-recessed text-hull border-[#C8C8C0]" },
    OUTREACH_QUEUED: { label: "QUEUED", cls: "bg-harbor-tint text-harbor border-harbor-border" },
    ASSISTED_READY: { label: "ASSISTED", cls: "bg-recessed text-hull border-[#C8C8C0]" },
    INITIAL_SENT: { label: "INQUIRY SENT", cls: "bg-harbor-tint text-harbor border-harbor-border" },
    PARTIAL_QUOTE_FOLLOWUP: { label: "FOLLOWING UP", cls: "bg-[#FEF8E8] text-[#9A5B13] border-[#F0D48A]" },
    REQUESTING_WAREHOUSE_DETAILS: { label: "STEP 4 · WH", cls: "bg-harbor-tint text-harbor border-harbor-border" },
    COMPLETE_QUALIFIED: { label: "QUALIFIED", cls: "bg-[#ECF7F1] text-[#157347] border-[#B7DFC9]" },
    COMPLETE_FLAGGED: { label: "COMPLETE · FLAGGED", cls: "bg-[#FEF8E8] text-[#9A5B13] border-[#F0D48A]" },
    UNRESPONSIVE: { label: "UNRESPONSIVE", cls: "bg-recessed text-ink-subtle border-rule" },
    DISQUALIFIED_HARD: { label: "DISQUALIFIED", cls: "bg-[#FEF2F2] text-[#B42318] border-[#F5B8B4]" },
  };
  const item = map[state] || { label: state, cls: "bg-recessed text-ink-muted border-rule" };
  return (
    <span
      className={`inline-flex items-center rounded-sm border px-1.5 py-0.5 font-mono text-[10px] font-semibold tracking-wide ${item.cls}`}
    >
      {item.label}
    </span>
  );
};
