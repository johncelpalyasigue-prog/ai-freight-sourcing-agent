import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Building2,
  Check,
  Copy,
  ExternalLink,
  Mail,
  MessageCircle,
  MessageSquarePlus,
  Pencil,
  Send,
  Trash2,
  Warehouse,
  X,
} from "lucide-react";
import { api, AssistedDraft } from "../api/client";
import { FlagBadge, StateBadge } from "./FlagBadge";
import { PasteReplyModal } from "./PasteReplyModal";

interface ForwarderDrawerProps {
  forwarderId: number;
  onClose: () => void;
}

export const ForwarderDrawer: React.FC<ForwarderDrawerProps> = ({ forwarderId, onClose }) => {
  const qc = useQueryClient();
  const [showPaste, setShowPaste] = useState(false);
  const [draft, setDraft] = useState<AssistedDraft | null>(null);
  const [copied, setCopied] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [editingContact, setEditingContact] = useState(false);
  const [contactForm, setContactForm] = useState({
    primary_email: "",
    whatsapp_number: "",
    wechat_id: "",
    telegram_handle: "",
    website_url: "",
  });

  const { data: fwd, isLoading } = useQuery({
    queryKey: ["forwarder", forwarderId],
    queryFn: () => api.getForwarder(forwarderId),
  });

  const outreachMut = useMutation({
    mutationFn: () => api.triggerOutreach(forwarderId),
    onSuccess: (m) => {
      qc.invalidateQueries({ queryKey: ["forwarder", forwarderId] });
      qc.invalidateQueries({ queryKey: ["forwarders"] });
      qc.invalidateQueries({ queryKey: ["stats"] });
      setFeedback(`Initial bilingual email ${m.status === "dry_run" ? "simulated (Dry-Run)" : "sent"}!`);
    },
    onError: (e: Error) => setFeedback(`Error: ${e.message}`),
  });

  const whMut = useMutation({
    mutationFn: () => api.requestWarehouse(forwarderId),
    onSuccess: (m) => {
      qc.invalidateQueries({ queryKey: ["forwarder", forwarderId] });
      qc.invalidateQueries({ queryKey: ["forwarders"] });
      setFeedback(`Step 4 warehouse request ${m.status === "dry_run" ? "simulated (Dry-Run)" : "sent"}!`);
    },
    onError: (e: Error) => setFeedback(`Error: ${e.message}`),
  });

  const draftMut = useMutation({
    mutationFn: () => api.getAssistedDraft(forwarderId),
    onSuccess: (d) => setDraft(d),
  });

  const markSentMut = useMutation({
    mutationFn: (channel: string) => api.markAssistedSent(forwarderId, channel, draft?.message_text || ""),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["forwarder", forwarderId] });
      qc.invalidateQueries({ queryKey: ["forwarders"] });
      setFeedback("Logged assisted outreach message.");
    },
  });

  const deleteMut = useMutation({
    mutationFn: () => api.deleteForwarder(forwarderId),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["forwarders"] });
      qc.invalidateQueries({ queryKey: ["stats"] });
      onClose();
    },
  });

  const updateContactMut = useMutation({
    mutationFn: () => api.updateForwarder(forwarderId, contactForm),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["forwarder", forwarderId] });
      qc.invalidateQueries({ queryKey: ["forwarders"] });
      setEditingContact(false);
      setFeedback("Contact details updated.");
    },
  });

  const openMessengerWithCopy = async () => {
    const d = draft || (await api.getAssistedDraft(forwarderId));
    setDraft(d);
    navigator.clipboard.writeText(d.message_text);
    setFeedback("Message copied to clipboard! Paste with Ctrl+V in Facebook Messenger.");
    const url = fwd?.website_url || "";
    const fbMatch = url.match(/facebook\.com\/(?!groups\/|search\/|watch\/)([A-Za-z0-9._-]+)/i);
    const target = fbMatch ? `https://m.me/${fbMatch[1]}` : url || "https://www.facebook.com/messages/t/";
    window.open(target, "_blank", "noopener,noreferrer");
  };

  const copyDraft = () => {
    if (!draft) return;
    navigator.clipboard.writeText(draft.message_text);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  if (isLoading || !fwd) {
    return (
      <div className="fixed inset-0 z-40 flex justify-end bg-slate-900/40">
        <div className="flex h-full w-full max-w-2xl items-center justify-center bg-white p-8 text-sm text-slate-500">
          Loading forwarder profile...
        </div>
      </div>
    );
  }

  const q = fwd.quote;

  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-slate-900/40 backdrop-blur-xs">
      <div className="flex h-full w-full max-w-3xl flex-col bg-white shadow-2xl">
        {/* Header */}
        <div className="flex items-start justify-between border-b border-slate-200 px-6 py-4">
          <div className="space-y-1">
            <div className="flex items-center gap-2.5">
              <Building2 className="h-5 w-5 text-indigo-600" />
              <h2 className="text-lg font-bold text-slate-900">{fwd.company_name}</h2>
              <StateBadge state={fwd.state} />
            </div>
            <div className="flex flex-wrap items-center gap-3 text-xs text-slate-500">
              {fwd.google_rating != null && (
                <span className="inline-flex items-center rounded-md border border-amber-200 bg-amber-50 px-2 py-0.5 font-mono text-[11px] font-semibold text-amber-800">
                  ★ {fwd.google_rating.toFixed(1)} ({fwd.google_reviews_count ?? 0} Google reviews)
                </span>
              )}
              {fwd.primary_email && <span className="font-mono">{fwd.primary_email}</span>}
              {fwd.phone_numbers && fwd.phone_numbers.length > 0 && (
                <span className="font-mono">Tel: {fwd.phone_numbers[0]}</span>
              )}
              {fwd.whatsapp_number && <span className="font-mono">WA: {fwd.whatsapp_number}</span>}
              {fwd.wechat_id && <span className="font-mono">WeChat: {fwd.wechat_id}</span>}
              {fwd.telegram_handle && <span className="font-mono">TG: {fwd.telegram_handle}</span>}
              {fwd.website_url && (
                <a
                  href={fwd.website_url}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 text-indigo-600 hover:underline"
                >
                  {fwd.domain === "facebook.com" ? "Open FB Page" : "Website"} <ExternalLink className="h-3 w-3" />
                </a>
              )}
            </div>
            {fwd.maps_address && (
              <div className="text-[11px] text-slate-500">📍 Verified Maps Address: {fwd.maps_address}</div>
            )}
          </div>
          <div className="flex items-center gap-2">
            <button
              onClick={() => {
                if (confirm(`Delete ${fwd.company_name}?`)) deleteMut.mutate();
              }}
              className="rounded-lg p-1.5 text-slate-400 hover:bg-rose-50 hover:text-rose-600"
              title="Delete forwarder"
            >
              <Trash2 className="h-4 w-4" />
            </button>
            <button onClick={onClose} className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700">
              <X className="h-5 w-5" />
            </button>
          </div>
        </div>

        {/* Action Toolbar */}
        <div className="flex flex-wrap items-center gap-2 border-b border-slate-200 bg-slate-50 px-6 py-3">
          {fwd.primary_email && (
            <>
              <button
                onClick={() => outreachMut.mutate()}
                disabled={outreachMut.isPending}
                className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
              >
                <Mail className="h-3.5 w-3.5" />
                Send Initial Bilingual Email
              </button>
              <button
                onClick={() => whMut.mutate()}
                disabled={whMut.isPending}
                className="inline-flex items-center gap-1.5 rounded-lg border border-cyan-300 bg-cyan-50 px-3 py-1.5 text-xs font-semibold text-cyan-800 hover:bg-cyan-100 disabled:opacity-50"
              >
                <Warehouse className="h-3.5 w-3.5" />
                Request CN/PH Warehouses (Step 4)
              </button>
            </>
          )}
          <button
            onClick={() => draftMut.mutate()}
            disabled={draftMut.isPending}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-100"
          >
            <Send className="h-3.5 w-3.5" />
            Generate WA / WeChat / TG Message
          </button>
          {fwd.domain === "facebook.com" && (
            <button
              onClick={openMessengerWithCopy}
              className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-blue-700"
            >
              <MessageCircle className="h-3.5 w-3.5" />
              Copy & Open FB Messenger
            </button>
          )}
          <button
            onClick={() => {
              setContactForm({
                primary_email: fwd.primary_email || "",
                whatsapp_number: fwd.whatsapp_number || "",
                wechat_id: fwd.wechat_id || "",
                telegram_handle: fwd.telegram_handle || "",
                website_url: fwd.website_url || "",
              });
              setEditingContact((v) => !v);
            }}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-100"
          >
            <Pencil className="h-3.5 w-3.5" /> Edit Contact
          </button>
          <button
            onClick={() => setShowPaste(true)}
            className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700"
          >
            <MessageSquarePlus className="h-3.5 w-3.5" />
            Paste Reply / Upload Rate Card
          </button>
        </div>

        {feedback && (
          <div className="border-b border-indigo-100 bg-indigo-50 px-6 py-2 text-xs font-medium text-indigo-800">
            {feedback}
          </div>
        )}

        {/* Scrollable Content */}
        <div className="flex-1 space-y-6 overflow-y-auto p-6">
          {editingContact && (
            <div className="rounded-xl border border-slate-300 bg-slate-50 p-4 space-y-3">
              <div className="text-xs font-bold text-slate-800">Edit Forwarder Contacts</div>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                <input
                  value={contactForm.primary_email}
                  onChange={(e) => setContactForm({ ...contactForm, primary_email: e.target.value })}
                  placeholder="Email"
                  className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs"
                />
                <input
                  value={contactForm.whatsapp_number}
                  onChange={(e) => setContactForm({ ...contactForm, whatsapp_number: e.target.value })}
                  placeholder="WhatsApp (+63 / +86)"
                  className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs"
                />
                <input
                  value={contactForm.wechat_id}
                  onChange={(e) => setContactForm({ ...contactForm, wechat_id: e.target.value })}
                  placeholder="WeChat ID"
                  className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs"
                />
                <input
                  value={contactForm.telegram_handle}
                  onChange={(e) => setContactForm({ ...contactForm, telegram_handle: e.target.value })}
                  placeholder="Telegram (@handle)"
                  className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs"
                />
                <input
                  value={contactForm.website_url}
                  onChange={(e) => setContactForm({ ...contactForm, website_url: e.target.value })}
                  placeholder="Website / FB Page URL"
                  className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs sm:col-span-2"
                />
              </div>
              <div className="flex justify-end gap-2">
                <button
                  onClick={() => setEditingContact(false)}
                  className="rounded-lg border border-slate-300 bg-white px-3 py-1 text-xs font-semibold text-slate-700"
                >
                  Cancel
                </button>
                <button
                  onClick={() => updateContactMut.mutate()}
                  disabled={updateContactMut.isPending}
                  className="rounded-lg bg-indigo-600 px-3 py-1 text-xs font-semibold text-white hover:bg-indigo-700"
                >
                  Save Contacts
                </button>
              </div>
            </div>
          )}

          {/* Assisted Draft Box */}
          {draft && (
            <div className="rounded-xl border border-indigo-200 bg-indigo-50/40 p-4">
              <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                <span className="text-xs font-bold uppercase tracking-wide text-indigo-800">
                  Assisted Outreach Draft ({draft.stage} · {draft.language})
                </span>
                <div className="flex items-center gap-2">
                  <button
                    onClick={copyDraft}
                    className="inline-flex items-center gap-1 rounded-md bg-white px-2.5 py-1 text-xs font-semibold text-slate-700 shadow-xs ring-1 ring-slate-200 hover:bg-slate-50"
                  >
                    {copied ? <Check className="h-3.5 w-3.5 text-emerald-600" /> : <Copy className="h-3.5 w-3.5" />}
                    {copied ? "Copied!" : "Copy Message"}
                  </button>
                  {draft.whatsapp_url && (
                    <a
                      href={draft.whatsapp_url}
                      target="_blank"
                      rel="noreferrer"
                      className="rounded-md bg-emerald-600 px-2.5 py-1 text-xs font-semibold text-white hover:bg-emerald-700"
                    >
                      Open WhatsApp
                    </a>
                  )}
                  {draft.telegram_url && (
                    <a
                      href={draft.telegram_url}
                      target="_blank"
                      rel="noreferrer"
                      className="rounded-md bg-sky-600 px-2.5 py-1 text-xs font-semibold text-white hover:bg-sky-700"
                    >
                      Open Telegram
                    </a>
                  )}
                  <button
                    onClick={() => markSentMut.mutate("whatsapp")}
                    className="rounded-md bg-slate-800 px-2.5 py-1 text-xs font-semibold text-white hover:bg-slate-900"
                  >
                    Mark Sent
                  </button>
                </div>
              </div>
              <pre className="max-h-56 overflow-y-auto whitespace-pre-wrap rounded-lg border border-slate-200 bg-white p-3 font-sans text-xs text-slate-700">
                {draft.message_text}
              </pre>
            </div>
          )}

          {/* Structured Quote Card */}
          {q && (
            <div className="rounded-xl border border-slate-200 bg-white p-5">
              <div className="mb-4 flex items-center justify-between">
                <div>
                  <h3 className="text-sm font-bold text-slate-900">Extracted Quote & Requirement Flags</h3>
                  {q.ai_summary_en && <p className="mt-0.5 text-xs text-slate-600">{q.ai_summary_en}</p>}
                </div>
                <div className="text-right">
                  <div className="font-mono text-2xl font-bold text-slate-900">
                    {q.compliance_score}
                    <span className="text-xs font-normal text-slate-400">/100</span>
                  </div>
                  <div className="text-[11px] font-medium text-slate-500">Compliance Score</div>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-3 text-xs sm:grid-cols-3">
                <div className="rounded-lg bg-slate-50 p-3">
                  <div className="text-[11px] font-medium text-slate-500">LCL Rate / CBM</div>
                  <div className="mt-1 font-mono font-semibold text-slate-900">{q.lcl_rate_per_cbm || "—"}</div>
                  <div className="mt-1.5 flex items-center gap-1.5">
                    <FlagBadge flag={q.flags?.lcl_pro_rata} label={`Pro-rata: ${q.lcl_pro_rata_status}`} />
                  </div>
                </div>
                <div className="rounded-lg bg-slate-50 p-3">
                  <div className="text-[11px] font-medium text-slate-500">Airfreight (Weight/Vol) & FCL</div>
                  <div className="mt-1 font-mono font-semibold text-slate-900">{q.air_rate_per_kg || "—"}</div>
                  <div className="mt-1 text-[11px] text-slate-500">
                    Divisor: {q.air_volumetric_divisor || "—"}
                  </div>
                  {(q.fcl_20ft_rate || q.fcl_40ft_rate || q.fcl_40hq_rate) && (
                    <div className="mt-1 font-mono text-[11px] text-indigo-700">
                      FCL: {[q.fcl_20ft_rate, q.fcl_40ft_rate, q.fcl_40hq_rate].filter(Boolean).join(" / ")}
                    </div>
                  )}
                </div>
                <div className="rounded-lg bg-slate-50 p-3">
                  <div className="text-[11px] font-medium text-slate-500">Containers/Wk & Transit</div>
                  <div className="mt-1 font-mono font-semibold text-slate-900">{q.containers_per_week || "—"}</div>
                  <div className="mt-1 text-[11px] text-slate-600">
                    Sea: {q.lcl_transit_days || "—"} · Air: {q.air_transit_days || "—"}
                  </div>
                </div>
                <div className="rounded-lg bg-slate-50 p-3">
                  <div className="text-[11px] font-medium text-slate-500">Free Inspection</div>
                  <div className="mt-1.5">
                    <FlagBadge flag={q.flags?.free_inspection} label={q.free_inspection_status} />
                  </div>
                  {q.free_inspection_notes && <div className="mt-1 text-[11px] text-slate-500">{q.free_inspection_notes}</div>}
                </div>
                <div className="rounded-lg bg-slate-50 p-3">
                  <div className="text-[11px] font-medium text-slate-500">Fragile Tape Labeling</div>
                  <div className="mt-1.5">
                    <FlagBadge flag={q.flags?.fragile_tape} label={q.fragile_tape_status} />
                  </div>
                  {q.fragile_tape_notes && <div className="mt-1 text-[11px] text-slate-500">{q.fragile_tape_notes}</div>}
                </div>
                <div className="rounded-lg bg-slate-50 p-3">
                  <div className="text-[11px] font-medium text-slate-500">DDP & COD (Delivery First)</div>
                  <div className="mt-1.5 flex flex-wrap gap-1">
                    <FlagBadge flag={q.flags?.ddp} label={`DDP: ${q.ddp_to_hc_status}`} />
                    <FlagBadge flag={q.flags?.cod} label={`COD: ${q.cod_delivery_first_status}`} />
                  </div>
                  {q.cod_notes && <div className="mt-1 text-[11px] text-slate-500">{q.cod_notes}</div>}
                </div>
              </div>

              {/* Step 4 Warehouses */}
              <div className="mt-4 grid grid-cols-1 gap-3 border-t border-slate-200 pt-4 sm:grid-cols-2">
                <div className="rounded-lg border border-slate-200 p-3 text-xs">
                  <div className="font-semibold text-slate-800">China Warehouse (Step 4)</div>
                  <p className="mt-1 text-slate-600">{q.china_warehouse_address || "Not provided yet"}</p>
                  {(q.china_contact_person || q.china_contact_number) && (
                    <p className="mt-1 font-mono text-[11px] text-slate-500">
                      {q.china_contact_person} {q.china_contact_number}
                    </p>
                  )}
                </div>
                <div className="rounded-lg border border-slate-200 p-3 text-xs">
                  <div className="font-semibold text-slate-800">Philippines Warehouse & Contact (Step 4)</div>
                  <p className="mt-1 text-slate-600">{q.ph_warehouse_address || "Not provided yet"}</p>
                  <p className="mt-1 font-mono text-[11px] text-slate-700">
                    {q.ph_contact_person || "No contact name"} · {q.ph_contact_number || "No PH number"}
                  </p>
                </div>
              </div>
            </div>
          )}

          {/* Conversation History */}
          <div>
            <h3 className="mb-3 text-sm font-bold text-slate-900">
              Bilingual Conversation Thread ({fwd.messages?.length ?? 0})
            </h3>
            {(!fwd.messages || fwd.messages.length === 0) ? (
              <div className="rounded-xl border border-dashed border-slate-300 p-6 text-center text-xs text-slate-500">
                No messages yet. Send the initial bilingual inquiry or paste a WeChat/WhatsApp reply above.
              </div>
            ) : (
              <div className="space-y-3">
                {fwd.messages.map((m) => (
                  <div
                    key={m.id}
                    className={`rounded-xl border p-4 text-xs ${
                      m.direction === "outbound"
                        ? "border-indigo-200 bg-indigo-50/50"
                        : "border-emerald-200 bg-emerald-50/40"
                    }`}
                  >
                    <div className="mb-2 flex items-center justify-between text-[11px] text-slate-500">
                      <span className="font-bold uppercase text-slate-800">
                        {m.direction === "outbound" ? "Agent → Forwarder" : "Forwarder → Agent"} ({m.channel}) ·{" "}
                        <span className="font-mono">{m.status}</span>
                      </span>
                      <span>{new Date(m.created_at).toLocaleString()}</span>
                    </div>
                    {m.subject && <div className="mb-1.5 font-semibold text-slate-800">{m.subject}</div>}
                    {m.direction === "inbound" && m.body_english && m.body_english !== m.body_original ? (
                      <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                        <div className="rounded-lg bg-white p-2.5 ring-1 ring-slate-200">
                          <div className="mb-1 text-[10px] font-bold uppercase text-emerald-700">English Translation</div>
                          <div className="whitespace-pre-wrap text-slate-800">{m.body_english}</div>
                        </div>
                        <div className="rounded-lg bg-slate-50 p-2.5 ring-1 ring-slate-200">
                          <div className="mb-1 text-[10px] font-bold uppercase text-slate-500">Original Message</div>
                          <div className="whitespace-pre-wrap text-slate-700">{m.body_original}</div>
                        </div>
                      </div>
                    ) : (
                      <div className="whitespace-pre-wrap text-slate-700">{m.body_original}</div>
                    )}
                    {m.attachments && m.attachments.length > 0 && (
                      <div className="mt-2 flex flex-wrap gap-2">
                        {m.attachments.map((a, i) => (
                          <span
                            key={i}
                            className="inline-flex items-center rounded-md bg-white px-2 py-1 font-mono text-[11px] text-slate-700 ring-1 ring-slate-200"
                          >
                            📎 {a.filename}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>

      {showPaste && (
        <PasteReplyModal
          forwarderId={fwd.id}
          companyName={fwd.company_name}
          onClose={() => setShowPaste(false)}
        />
      )}
    </div>
  );
};
