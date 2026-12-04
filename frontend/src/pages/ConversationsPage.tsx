import React, { useEffect, useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  ExternalLink,
  Mail,
  MessageSquare,
  MessageSquarePlus,
  Search,
  Send,
} from "lucide-react";
import { api, Forwarder } from "../api/client";
import { StateBadge } from "../components/FlagBadge";
import { PasteReplyModal } from "../components/PasteReplyModal";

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
      <span className="inline-flex items-center rounded bg-orange-100 px-1.5 py-0.5 text-[10px] font-bold text-orange-800">
        Alibaba RFQ
      </span>
    );
  }
  if (ch === "alibaba") {
    return (
      <span className="inline-flex items-center rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-bold text-amber-800">
        Alibaba
      </span>
    );
  }
  if (ch === "facebook") {
    return (
      <span className="inline-flex items-center rounded bg-blue-100 px-1.5 py-0.5 text-[10px] font-bold text-blue-800">
        Facebook
      </span>
    );
  }
  return (
    <span className="inline-flex items-center rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-semibold text-slate-600">
      Web/Email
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

  const { data: forwarders = [] } = useQuery({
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

  const { data: detail } = useQuery({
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
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">Bilingual Inbox & Assisted Chat</h1>
          <p className="mt-0.5 text-sm text-slate-500">
            Live Alibaba & Facebook conversations with English translations, extracted quotes, and manual paste
          </p>
        </div>
        <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 px-2.5 py-1 text-[11px] font-semibold text-emerald-700 ring-1 ring-emerald-200">
          <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-emerald-500" />
          Auto-refresh 8s
        </span>
      </div>

      <div className="grid h-[calc(100vh-220px)] min-h-[540px] grid-cols-1 overflow-hidden rounded-xl border border-slate-200 bg-white lg:grid-cols-12">
        {/* Left Thread List */}
        <div className="flex flex-col overflow-hidden border-r border-slate-200 lg:col-span-4">
          {/* Filter & Search Bar */}
          <div className="space-y-2 border-b border-slate-200 bg-slate-50 p-3">
            <div className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-400" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search forwarder..."
                className="w-full rounded-lg border border-slate-200 bg-white py-1.5 pl-8 pr-2.5 text-xs focus:border-indigo-500 focus:outline-none"
              />
            </div>

            <div className="flex flex-wrap items-center justify-between gap-1.5">
              <div className="flex items-center gap-1">
                {(
                  [
                    ["all", `All (${counts.all})`],
                    ["alibaba", `Alibaba (${counts.alibaba})`],
                    ["facebook", `FB (${counts.facebook})`],
                  ] as [ChannelFilter, string][]
                ).map(([key, label]) => (
                  <button
                    key={key}
                    onClick={() => setChannelFilter(key)}
                    className={`rounded-md px-2 py-1 text-[11px] font-semibold transition ${
                      channelFilter === key
                        ? "bg-indigo-600 text-white"
                        : "bg-white text-slate-600 ring-1 ring-slate-200 hover:bg-slate-100"
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </div>

              <label className="inline-flex cursor-pointer items-center gap-1.5 text-[11px] font-medium text-slate-600">
                <input
                  type="checkbox"
                  checked={activeOnly}
                  onChange={(e) => setActiveOnly(e.target.checked)}
                  className="h-3.5 w-3.5 rounded border-slate-300 text-indigo-600"
                />
                Active only
              </label>
            </div>
          </div>

          <div className="flex-1 overflow-y-auto">
            {filteredForwarders.length === 0 ? (
              <div className="p-6 text-center text-xs text-slate-500">
                No matching conversations. Uncheck &quot;Active only&quot; to see uncontacted leads.
              </div>
            ) : (
              <div className="divide-y divide-slate-100">
                {filteredForwarders.map((f) => (
                  <button
                    key={f.id}
                    onClick={() => setSelectedId(f.id)}
                    className={`w-full px-4 py-3 text-left transition ${
                      activeId === f.id ? "bg-indigo-50" : "hover:bg-slate-50"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="truncate text-sm font-semibold text-slate-900">{f.company_name}</span>
                      <span className="shrink-0 rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[11px] font-bold text-slate-700">
                        {f.quote?.compliance_score ?? 0}
                      </span>
                    </div>
                    <div className="mt-1.5 flex items-center justify-between gap-1.5">
                      <div className="flex items-center gap-1.5">
                        <ChannelPill f={f} />
                        <StateBadge state={f.state} />
                      </div>
                      <span className="text-[11px] text-slate-400">{f.message_count} msgs</span>
                    </div>
                  </button>
                ))}
              </div>
            )}
          </div>
        </div>

        {/* Right Thread Viewer */}
        <div className="flex flex-col overflow-hidden lg:col-span-8">
          {!detail ? (
            <div className="flex flex-1 items-center justify-center text-xs text-slate-500">
              Select a forwarder to view conversation
            </div>
          ) : (
            <>
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 bg-slate-50 px-5 py-3">
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="truncate font-bold text-slate-900">{detail.company_name}</span>
                    <ChannelPill f={detail} />
                  </div>
                  <div className="mt-0.5 flex flex-wrap items-center gap-2 font-mono text-[11px] text-slate-500">
                    {detail.primary_email && <span>Email: {detail.primary_email}</span>}
                    {detail.whatsapp_number && <span>WA: {detail.whatsapp_number}</span>}
                    {detail.wechat_id && <span>WeChat: {detail.wechat_id}</span>}
                    {!detail.primary_email && !detail.whatsapp_number && !detail.wechat_id && (
                      <span>Chat-only (no direct email/WA captured yet)</span>
                    )}
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  {detail.website_url && (
                    <a
                      href={detail.website_url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-100"
                    >
                      <ExternalLink className="h-3.5 w-3.5" />
                      {detailChannel === "facebook" ? "Open FB" : "Open Page"}
                    </a>
                  )}
                  <button
                    onClick={() => setShowPaste(true)}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700"
                  >
                    <MessageSquarePlus className="h-3.5 w-3.5" /> Paste Reply / Rate Card
                  </button>
                </div>
              </div>

              {/* Extracted Quote Quick Strip */}
              <div className="flex flex-wrap items-center gap-2 border-b border-slate-200 bg-white px-5 py-2 text-[11px]">
                <span className="rounded-md bg-slate-100 px-2 py-0.5 font-semibold text-slate-700">
                  Air: {quote?.air_rate_per_kg ? `${quote.air_currency || ""} ${quote.air_rate_per_kg}/kg` : "—"}
                </span>
                <span className="rounded-md bg-slate-100 px-2 py-0.5 font-semibold text-slate-700">
                  LCL: {quote?.lcl_rate_per_cbm ? `${quote.lcl_currency || ""} ${quote.lcl_rate_per_cbm}/CBM` : "—"}
                </span>
                <span className="rounded-md bg-slate-100 px-2 py-0.5 font-semibold text-slate-700">
                  Transit: {quote?.air_transit_days || quote?.lcl_transit_days || "—"}
                </span>
                <span className="rounded-md bg-slate-100 px-2 py-0.5 font-semibold text-slate-700">
                  COD: {quote?.cod_delivery_first_status || "unknown"}
                </span>
                {flagEntries.map(([k, sev]) => (
                  <span
                    key={k}
                    className={`inline-flex items-center gap-1 rounded-md px-2 py-0.5 font-semibold ${
                      sev === "red"
                        ? "bg-rose-100 text-rose-800"
                        : "bg-amber-100 text-amber-800"
                    }`}
                  >
                    <AlertTriangle className="h-3 w-3" />
                    {k.replace(/_/g, " ")}
                  </span>
                ))}
              </div>

              <div className="flex-1 space-y-3 overflow-y-auto p-5">
                {!detail.messages || detail.messages.length === 0 ? (
                  <div className="flex h-full flex-col items-center justify-center gap-2 text-xs text-slate-400">
                    <MessageSquare className="h-8 w-8" />
                    No messages yet in this thread.
                  </div>
                ) : (
                  <>
                    {detail.messages.map((m) => (
                      <div
                        key={m.id}
                        className={`rounded-xl border p-4 text-xs ${
                          m.direction === "outbound"
                            ? "ml-6 border-indigo-200 bg-indigo-50/50"
                            : "mr-6 border-emerald-200 bg-emerald-50/40"
                        }`}
                      >
                        <div className="mb-1.5 flex items-center justify-between text-[11px] text-slate-500">
                          <span className="font-bold uppercase text-slate-800">
                            {m.direction === "outbound" ? "Agent" : detail.company_name} · {m.channel} ({m.status})
                          </span>
                          <span>{new Date(m.created_at).toLocaleString()}</span>
                        </div>
                        {m.direction === "inbound" && m.body_english && m.body_english !== m.body_original ? (
                          <div className="space-y-2">
                            <div className="rounded-lg bg-white p-2.5 ring-1 ring-slate-200">
                              <div className="mb-0.5 text-[10px] font-bold uppercase text-emerald-700">
                                English Translation
                              </div>
                              <div className="whitespace-pre-wrap text-slate-800">{m.body_english}</div>
                            </div>
                            <div className="rounded-lg bg-slate-50 p-2.5 ring-1 ring-slate-200">
                              <div className="mb-0.5 text-[10px] font-bold uppercase text-slate-500">Original</div>
                              <div className="whitespace-pre-wrap text-slate-600">{m.body_original}</div>
                            </div>
                          </div>
                        ) : (
                          <div className="whitespace-pre-wrap text-slate-700">{m.body_original}</div>
                        )}
                      </div>
                    ))}
                    <div ref={messagesEndRef} />
                  </>
                )}
              </div>

              {detail.primary_email ? (
                <div className="border-t border-slate-200 bg-slate-50 p-3">
                  <div className="mb-1.5 flex items-center justify-between text-[11px] text-slate-500">
                    <span>
                      Manual Email Reply → <strong className="text-slate-700">{detail.primary_email}</strong>
                    </span>
                    <span className="text-[10px]">FB &amp; Alibaba replies run automatically via Live Browser</span>
                  </div>
                  {manualNotice && <div className="mb-2 text-xs font-medium text-indigo-700">{manualNotice}</div>}
                  <div className="flex gap-2">
                    <textarea
                      rows={2}
                      value={manualBody}
                      onChange={(e) => setManualBody(e.target.value)}
                      placeholder="Write a manual email reply (Email channel only)..."
                      className="flex-1 rounded-lg border border-slate-300 bg-white p-2 text-xs focus:border-indigo-500 focus:outline-none"
                    />
                    <button
                      onClick={() => sendManualMut.mutate()}
                      disabled={!manualBody.trim() || sendManualMut.isPending}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
                    >
                      <Mail className="h-3.5 w-3.5" />
                      <Send className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>
              ) : (
                <div className="border-t border-slate-200 bg-slate-50 px-5 py-2.5 text-[11px] text-slate-500">
                  Autonomous {detailChannel === "facebook" ? "Facebook Messenger" : "Alibaba"} chat is handled via Live
                  Browser. Use <strong>Paste Reply / Rate Card</strong> above to log WhatsApp/WeChat screenshots.
                </div>
              )}
            </>
          )}
        </div>
      </div>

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
