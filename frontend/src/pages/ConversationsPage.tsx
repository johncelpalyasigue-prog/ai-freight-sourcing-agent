import React, { useEffect, useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertCircle,
  AlertTriangle,
  ExternalLink,
  Mail,
  MessageSquare,
  MessageSquarePlus,
  RefreshCw,
  Search,
  Send,
} from "lucide-react";
import { api, Forwarder } from "../api/client";
import { StateBadge } from "../components/FlagBadge";
import { PasteReplyModal } from "../components/PasteReplyModal";
import { WaybillStrip } from "../components/WaybillStrip";

type ChannelFilter = "all" | "alibaba" | "facebook";

function detectChannel(f: Forwarder): "alibaba" | "alibaba_rfq" | "facebook" | "other" {
  const src = (f.source || "").toLowerCase();
  const url = (f.website_url || "").toLowerCase();
  if (src === "alibaba_inbound") return "alibaba_rfq";
  if (src.startsWith("alibaba") || url.includes("alibaba.com")) return "alibaba";
  if (src.startsWith("facebook") || src.startsWith("fb") || url.includes("facebook.com")) return "facebook";
  return "other";
}

function ChannelPill({ f }: { f: Forwarder }) {
  const ch = detectChannel(f);
  if (ch === "alibaba_rfq") {
    return (
      <span className="inline-flex items-center rounded-sm border border-[#F0D48A] bg-[#FEF8E8] px-1.5 py-0.5 font-mono text-[10px] font-semibold text-[#9A5B13]">
        ALI RFQ
      </span>
    );
  }
  if (ch === "alibaba") {
    return (
      <span className="inline-flex items-center rounded-sm border border-[#F0D48A] bg-[#FEF8E8] px-1.5 py-0.5 font-mono text-[10px] font-semibold text-[#9A5B13]">
        ALIBABA
      </span>
    );
  }
  if (ch === "facebook") {
    return (
      <span className="inline-flex items-center rounded-sm border border-harbor-border bg-harbor-tint px-1.5 py-0.5 font-mono text-[10px] font-semibold text-harbor">
        FACEBOOK
      </span>
    );
  }
  return (
    <span className="inline-flex items-center rounded-sm border border-rule bg-recessed px-1.5 py-0.5 font-mono text-[10px] font-semibold text-ink-muted">
      EMAIL
    </span>
  );
}

export const ConversationsPage: React.FC = () => {
  const qc = useQueryClient();
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [channelFilter, setChannelFilter] = useState<ChannelFilter>("all");
  const [activeOnly, setActiveOnly] = useState(true);
  const [search, setSearch] = useState("");
  const [showPaste, setShowPaste] = useState(false);
  const [manualBody, setManualBody] = useState("");
  const [manualNotice, setManualNotice] = useState<string | null>(null);
  const messagesEndRef = useRef<HTMLDivElement | null>(null);

  const {
    data: forwarders = [],
    isLoading: listLoading,
    isError: listError,
    refetch: refetchList,
  } = useQuery({
    queryKey: ["forwarders", "conversations"],
    queryFn: () => api.listForwarders({ sort_by: "recent" }),
    refetchInterval: 8000,
  });

  const filteredForwarders = useMemo(() => {
    const q = search.trim().toLowerCase();
    return forwarders.filter((f) => {
      if (activeOnly && (f.message_count || 0) === 0) return false;
      const ch = detectChannel(f);
      if (channelFilter === "alibaba" && ch !== "alibaba" && ch !== "alibaba_rfq") return false;
      if (channelFilter === "facebook" && ch !== "facebook") return false;
      if (q && !f.company_name.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [forwarders, activeOnly, channelFilter, search]);

  const counts = useMemo(() => {
    const base = activeOnly ? forwarders.filter((f) => (f.message_count || 0) > 0) : forwarders;
    let ali = 0;
    let fb = 0;
    for (const f of base) {
      const ch = detectChannel(f);
      if (ch === "alibaba" || ch === "alibaba_rfq") ali += 1;
      else if (ch === "facebook") fb += 1;
    }
    return { all: base.length, alibaba: ali, facebook: fb };
  }, [forwarders, activeOnly]);

  const activeId =
    selectedId && filteredForwarders.some((f) => f.id === selectedId)
      ? selectedId
      : filteredForwarders[0]?.id ?? null;

  const { data: detail, isLoading: detailLoading } = useQuery({
    queryKey: ["forwarder", activeId],
    queryFn: () => api.getForwarder(activeId!),
    enabled: activeId !== null,
    refetchInterval: 8000,
  });

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [activeId, detail?.messages?.length]);

  const sendManualMut = useMutation({
    mutationFn: () => api.sendManualEmail(activeId!, { body: manualBody }),
    onSuccess: (m) => {
      qc.invalidateQueries({ queryKey: ["forwarder", activeId] });
      setManualBody("");
      setManualNotice(`Email ${m.status === "dry_run" ? "logged (Dry-Run)" : "sent"}.`);
      setTimeout(() => setManualNotice(null), 3000);
    },
    onError: (e: Error) => setManualNotice(`Error: ${e.message}`),
  });

  const detailChannel = detail ? detectChannel(detail) : "other";
  const quote = detail?.quote;
  const flagEntries = Object.entries(quote?.flags || {}).filter(([, v]) => v === "red" || v === "yellow");

  return (
    <div className="space-y-4 manifest-reveal">
      <div className="flex flex-wrap items-end justify-between gap-3 border-b border-rule pb-4">
        <div>
          <div className="manifest-kicker">05 · CORRESPONDENCE DESK</div>
          <h1 className="manifest-title mt-1">Bilingual Inbox & Rate Capture</h1>
          <p className="mt-1 max-w-[65ch] text-xs leading-relaxed text-ink-muted">
            Live Alibaba and Facebook Messenger threads with automatic English translations, extracted rates, and manual paste.
          </p>
        </div>
        <span className="inline-flex items-center gap-1.5 rounded-sm border border-[#B7DFC9] bg-[#ECF7F1] px-2.5 py-1 font-mono text-[10px] font-semibold text-[#157347]">
          <span className="h-1.5 w-1.5 rounded-full bg-[#157347]" />
          LIVE POLL · 8S
        </span>
      </div>

      {listError && (
        <div className="flex items-center justify-between rounded-md border border-[#F5B8B4] bg-[#FEF2F2] px-4 py-3 text-xs text-[#B42318]">
          <span className="inline-flex items-center gap-2 font-medium">
            <AlertCircle className="h-4 w-4" strokeWidth={1.75} />
            Unable to load conversation threads.
          </span>
          <button
            onClick={() => refetchList()}
            className="inline-flex items-center gap-1 rounded-sm border border-[#F5B8B4] bg-white px-2.5 py-1 font-mono text-[11px] font-semibold"
          >
            <RefreshCw className="h-3 w-3" strokeWidth={1.75} /> Retry
          </button>
        </div>
      )}

      <section className="manifest-panel overflow-hidden">
        <WaybillStrip
          index="WB-05"
          origin="ALIBABA · FB · EMAIL"
          destination="EXTRACTED QUOTES"
          modeTag="EN / ZH SYNC"
          rightMeta={
            <span>
              <strong className="text-hull">{counts.all}</strong> THREADS
            </span>
          }
        />

        <div className="grid min-h-[540px] grid-cols-1 lg:h-[calc(100dvh-250px)] lg:grid-cols-12">
          {/* Left Thread List */}
          <div className="flex flex-col overflow-hidden border-b border-rule lg:col-span-4 lg:border-b-0 lg:border-r">
            <div className="space-y-2.5 border-b border-rule bg-paper/70 p-3">
              <div className="relative">
                <Search
                  className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-ink-subtle"
                  strokeWidth={1.75}
                />
                <input
                  type="text"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Search forwarder..."
                  className="manifest-input !py-1.5 pl-8"
                />
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-1">
                  {(
                    [
                      ["all", `ALL ${counts.all}`],
                      ["alibaba", `ALI ${counts.alibaba}`],
                      ["facebook", `FB ${counts.facebook}`],
                    ] as [ChannelFilter, string][]
                  ).map(([key, label]) => (
                    <button
                      key={key}
                      onClick={() => setChannelFilter(key)}
                      className={`rounded-sm border px-2 py-1 font-mono text-[10px] font-semibold transition active:scale-[0.98] ${
                        channelFilter === key
                          ? "border-harbor bg-harbor text-white"
                          : "border-rule bg-ledger text-ink-muted hover:text-hull"
                      }`}
                    >
                      {label}
                    </button>
                  ))}
                </div>

                <label className="inline-flex cursor-pointer items-center gap-1.5 text-[11px] font-medium text-ink-muted">
                  <input
                    type="checkbox"
                    checked={activeOnly}
                    onChange={(e) => setActiveOnly(e.target.checked)}
                    className="h-3.5 w-3.5 rounded-sm border-rule accent-[#0F6B6B]"
                  />
                  Active only
                </label>
              </div>
            </div>

            <div className="max-h-[340px] flex-1 overflow-y-auto lg:max-h-none">
              {listLoading ? (
                <div className="divide-y divide-rule p-3">
                  {[0, 1, 2, 3].map((i) => (
                    <div key={i} className="space-y-2 py-3">
                      <div className="h-4 w-40 animate-pulse rounded-sm bg-recessed" />
                      <div className="h-3 w-28 animate-pulse rounded-sm bg-recessed" />
                    </div>
                  ))}
                </div>
              ) : filteredForwarders.length === 0 ? (
                <div className="p-6 text-center">
                  <div className="text-xs font-semibold text-hull">No matching threads</div>
                  <p className="mt-1 text-[11px] text-ink-muted">
                    Uncheck &ldquo;Active only&rdquo; to inspect uncontacted forwarders.
                  </p>
                </div>
              ) : (
                <div className="divide-y divide-rule">
                  {filteredForwarders.map((f) => (
                    <button
                      key={f.id}
                      onClick={() => setSelectedId(f.id)}
                      className={`relative w-full px-4 py-3 text-left transition-colors ${
                        activeId === f.id ? "bg-harbor-tint/65" : "hover:bg-paper"
                      }`}
                    >
                      {activeId === f.id && (
                        <span className="absolute inset-y-0 left-0 w-[3px] bg-harbor" aria-hidden="true" />
                      )}
                      <div className="flex items-center justify-between gap-2">
                        <span className="truncate text-xs font-semibold text-hull">{f.company_name}</span>
                        <span className="shrink-0 rounded-sm border border-rule bg-ledger px-1.5 py-0.5 font-mono text-[10px] font-semibold text-hull">
                          {f.quote?.compliance_score ?? 0}
                        </span>
                      </div>
                      <div className="mt-1.5 flex items-center justify-between gap-1.5">
                        <div className="flex flex-wrap items-center gap-1">
                          <ChannelPill f={f} />
                          <StateBadge state={f.state} />
                        </div>
                        <span className="font-mono text-[10px] text-ink-subtle">{f.message_count}m</span>
                      </div>
                    </button>
                  ))}
                </div>
              )}
            </div>
          </div>

          {/* Right Thread Viewer */}
          <div className="flex flex-col overflow-hidden lg:col-span-8">
            {detailLoading && activeId !== null ? (
              <div className="space-y-4 p-6">
                <div className="h-5 w-52 animate-pulse rounded-sm bg-recessed" />
                <div className="h-24 w-4/5 animate-pulse rounded-sm bg-recessed" />
                <div className="ml-auto h-20 w-3/4 animate-pulse rounded-sm bg-recessed" />
              </div>
            ) : !detail ? (
              <div className="flex flex-1 flex-col items-center justify-center p-8 text-center">
                <MessageSquare className="h-6 w-6 text-ink-subtle" strokeWidth={1.5} />
                <div className="mt-2 text-xs font-semibold text-hull">Select a thread from the left manifest</div>
                <p className="mt-0.5 text-[11px] text-ink-muted">
                  Extracted rates, contact details, and bilingual transcripts appear here.
                </p>
              </div>
            ) : (
              <>
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-rule bg-paper/60 px-5 py-3">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="truncate text-sm font-semibold text-hull">{detail.company_name}</span>
                      <ChannelPill f={detail} />
                    </div>
                    <div className="mt-0.5 flex flex-wrap items-center gap-3 font-mono text-[11px] text-ink-muted">
                      {detail.primary_email && <span>EMAIL {detail.primary_email}</span>}
                      {detail.whatsapp_number && <span>WA {detail.whatsapp_number}</span>}
                      {detail.wechat_id && <span>WX {detail.wechat_id}</span>}
                      {!detail.primary_email && !detail.whatsapp_number && !detail.wechat_id && (
                        <span>Platform chat only — direct contact not captured yet</span>
                      )}
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    {detail.website_url && (
                      <a
                        href={detail.website_url}
                        target="_blank"
                        rel="noreferrer"
                        className="manifest-btn-secondary !min-h-[32px] !py-1"
                      >
                        <ExternalLink className="h-3.5 w-3.5" strokeWidth={1.75} />
                        {detailChannel === "facebook" ? "Open FB" : "Open Store"}
                      </a>
                    )}
                    <button
                      onClick={() => setShowPaste(true)}
                      className="manifest-btn-primary !min-h-[32px] !py-1"
                    >
                      <MessageSquarePlus className="h-3.5 w-3.5" strokeWidth={1.75} /> Paste Reply / Rate Card
                    </button>
                  </div>
                </div>

                {/* Extracted Quote Strip */}
                <div className="flex flex-wrap items-center gap-2 border-b border-rule bg-ledger px-5 py-2 font-mono text-[11px]">
                  <span className="rounded-sm border border-rule bg-paper px-2 py-0.5 font-semibold text-hull">
                    AIR {quote?.air_rate_per_kg ? `${quote.air_currency || ""} ${quote.air_rate_per_kg}/kg`.trim() : "—"}
                  </span>
                  <span className="rounded-sm border border-rule bg-paper px-2 py-0.5 font-semibold text-hull">
                    LCL {quote?.lcl_rate_per_cbm ? `${quote.lcl_currency || ""} ${quote.lcl_rate_per_cbm}/CBM`.trim() : "—"}
                  </span>
                  <span className="rounded-sm border border-rule bg-paper px-2 py-0.5 text-ink-muted">
                    TRANSIT {quote?.air_transit_days || quote?.lcl_transit_days || "—"}
                  </span>
                  <span className="rounded-sm border border-rule bg-paper px-2 py-0.5 text-ink-muted">
                    COD {(quote?.cod_delivery_first_status || "unknown").toUpperCase()}
                  </span>
                  {flagEntries.map(([k, sev]) => (
                    <span
                      key={k}
                      className={`inline-flex items-center gap-1 rounded-sm border px-2 py-0.5 text-[10px] font-semibold uppercase ${
                        sev === "red"
                          ? "border-[#F5B8B4] bg-[#FEF2F2] text-[#B42318]"
                          : "border-[#F0D48A] bg-[#FEF8E8] text-[#9A5B13]"
                      }`}
                    >
                      <AlertTriangle className="h-3 w-3" strokeWidth={1.75} />
                      {k.replace(/_/g, " ")}
                    </span>
                  ))}
                </div>

                {/* Message Feed */}
                <div className="flex-1 space-y-3 overflow-y-auto bg-paper/35 p-5">
                  {!detail.messages || detail.messages.length === 0 ? (
                    <div className="flex h-full flex-col items-center justify-center gap-2 py-12 text-xs text-ink-subtle">
                      <MessageSquare className="h-6 w-6" strokeWidth={1.5} />
                      No messages logged in this thread yet.
                    </div>
                  ) : (
                    <>
                      {detail.messages.map((m) => (
                        <div
                          key={m.id}
                          className={`rounded-md border p-4 text-xs ${
                            m.direction === "outbound"
                              ? "ml-6 border-harbor-border bg-harbor-tint/55"
                              : "mr-6 border-rule bg-ledger"
                          }`}
                        >
                          <div className="mb-2 flex flex-wrap items-center justify-between gap-2 border-b border-rule/70 pb-1.5 font-mono text-[10px] text-ink-muted">
                            <span className="font-semibold uppercase text-hull">
                              {m.direction === "outbound" ? "AGENT" : detail.company_name} · {m.channel} ({m.status})
                            </span>
                            <span>{new Date(m.created_at).toLocaleString()}</span>
                          </div>
                          {m.direction === "inbound" && m.body_english && m.body_english !== m.body_original ? (
                            <div className="space-y-2">
                              <div className="rounded-sm border border-rule bg-paper/60 p-2.5">
                                <div className="mb-1 font-mono text-[10px] font-semibold uppercase text-harbor">
                                  English Translation
                                </div>
                                <div className="whitespace-pre-wrap leading-relaxed text-hull">{m.body_english}</div>
                              </div>
                              <div className="rounded-sm border border-rule bg-ledger p-2.5">
                                <div className="mb-1 font-mono text-[10px] font-semibold uppercase text-ink-subtle">
                                  Original
                                </div>
                                <div className="whitespace-pre-wrap leading-relaxed text-ink-muted">{m.body_original}</div>
                              </div>
                            </div>
                          ) : (
                            <div className="whitespace-pre-wrap leading-relaxed text-hull">{m.body_original}</div>
                          )}
                        </div>
                      ))}
                      <div ref={messagesEndRef} />
                    </>
                  )}
                </div>

                {detail.primary_email ? (
                  <div className="border-t border-rule bg-paper/70 p-3.5">
                    <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2 text-[11px] text-ink-muted">
                      <span>
                        Manual Email Reply → <strong className="font-mono text-hull">{detail.primary_email}</strong>
                      </span>
                      <span className="font-mono text-[10px] text-ink-subtle">
                        FB & Alibaba chat handled via Live Browser
                      </span>
                    </div>
                    {manualNotice && (
                      <div className="mb-2 font-mono text-[11px] font-medium text-harbor">{manualNotice}</div>
                    )}
                    <div className="flex gap-2">
                      <textarea
                        rows={2}
                        value={manualBody}
                        onChange={(e) => setManualBody(e.target.value)}
                        placeholder="Write a manual email reply (Email channel only)..."
                        className="manifest-input flex-1"
                      />
                      <button
                        onClick={() => sendManualMut.mutate()}
                        disabled={!manualBody.trim() || sendManualMut.isPending}
                        className="manifest-btn-primary shrink-0 px-4"
                        aria-label="Send manual email"
                      >
                        <Mail className="h-3.5 w-3.5" strokeWidth={1.75} />
                        <Send className="h-3.5 w-3.5" strokeWidth={1.75} />
                      </button>
                    </div>
                  </div>
                ) : (
                  <div className="border-t border-rule bg-paper/70 px-5 py-2.5 text-[11px] text-ink-muted">
                    Autonomous {detailChannel === "facebook" ? "Facebook Messenger" : "Alibaba"} replies run through the
                    Live Browser Deck. Use <strong className="text-hull">Paste Reply / Rate Card</strong> above for WhatsApp or WeChat logs.
                  </div>
                )}
              </>
            )}
          </div>
        </div>
      </section>

      {showPaste && detail && (
        <PasteReplyModal
          forwarderId={detail.id}
          companyName={detail.company_name}
          onClose={() => setShowPaste(false)}
        />
      )}
    </div>
  );
};
