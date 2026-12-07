import React from "react";
import { ArrowRight } from "lucide-react";

interface WaybillStripProps {
  index?: string;
  origin?: string;
  destination?: string;
  modeTag?: string;
  rightMeta?: React.ReactNode;
}

/**
 * Signature Element — CN -> MNL Waybill Manifest Strip.
 * Sustained across Command Center, Comparison Matrix, Bilingual Inbox,
 * Live Browser Deck, and Forwarder Drawer.
 */
export const WaybillStrip: React.FC<WaybillStripProps> = ({
  index = "WB-01",
  origin = "GZ · SZ · YW",
  destination = "MNL · BAESA 1106",
  modeTag = "DDP LCL / AIR",
  rightMeta,
}) => {
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 border-b border-rule bg-recessed/70 px-4 py-2">
      <div className="flex flex-wrap items-center gap-2.5">
        <span className="rounded-sm border border-hull/15 bg-hull px-1.5 py-0.5 font-mono text-[10px] font-semibold tracking-wider text-white">
          {index}
        </span>
        <div className="flex items-center gap-1.5 font-mono text-[11px] font-semibold tracking-wide text-hull">
          <span>{origin}</span>
          <span className="inline-flex items-center text-harbor" aria-hidden="true">
            <span className="h-[1px] w-4 bg-harbor/60" />
            <ArrowRight className="h-3 w-3" strokeWidth={1.75} />
          </span>
          <span>{destination}</span>
        </div>
        <span className="hidden rounded-sm border border-harbor-border bg-harbor-tint px-1.5 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-wider text-harbor sm:inline-flex">
          {modeTag}
        </span>
      </div>
      {rightMeta && <div className="flex items-center gap-2 font-mono text-[11px] text-ink-muted">{rightMeta}</div>}
    </div>
  );
};
