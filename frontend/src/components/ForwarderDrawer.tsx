import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Building2,
  Check,
  Copy,
  ExternalLink,
  Mail,
  MapPin,
  MessageCircle,
  MessageSquarePlus,
  Paperclip,
  Pencil,
  Send,
  Star,
  Trash2,
  Warehouse,
  X,
} from "lucide-react";
import { api, AssistedDraft } from "../api/client";
import { FlagBadge, StateBadge } from "./FlagBadge";
import { PasteReplyModal } from "./PasteReplyModal";
import { WaybillStrip } from "./WaybillStrip";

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
    viber_number: "",
    wechat_id: "",
    telegram_handle: "",
    website_url: "",
  });
  const [copiedContact, setCopiedContact] = useState<string | null>(null);

  const copyContactVal = (label: string, val: string) => {
    navigator.clipboard.writeText(val);
    setCopiedContact(label);
    setFeedback(`Copied ${label}: ${val}`);
    setTimeout(() => setCopiedContact(null), 1800);
  };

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
      setFeedback(`Initial bilingual email ${m.status === "dry_run" ? "simulated (Dry-Run)" : "sent"}.`);
    },
    onError: (e: Error) => setFeedback(`Error: ${e.message}`),
  });

  const whMut = useMutation({
    mutationFn: () => api.requestWarehouse(forwarderId),
    onSuccess: (m) => {
      qc.invalidateQueries({ queryKey: ["forwarder", forwarderId] });
      qc.invalidateQueries({ queryKey: ["forwarders"] });
      setFeedback(`Step 4 warehouse request ${m.status === "dry_run" ? "simulated (Dry-Run)" : "sent"}.`);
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
    setFeedback("Message copied to clipboard. Paste with Ctrl+V in Facebook Messenger.");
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
      <div className="fixed inset-0 z-40 flex justify-end bg-hull/40 backdrop-blur-[2px]">
        <div className="flex h-full w-full max-w-2xl flex-col bg-ledger p-6">
          <div className="h-6 w-56 animate-pulse rounded-sm bg-recessed" />
          <div className="mt-4 h-36 w-full animate-pulse rounded-sm bg-recessed" />
          <div className="mt-4 h-48 w-full animate-pulse rounded-sm bg-recessed" />
        </div>
      </div>
    );
  }

  const q = fwd.quote;

  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-hull/45 backdrop-blur-[2px]">
      <div className="flex h-full w-full max-w-3xl flex-col border-l border-rule bg-ledger shadow-2xl">
        <WaybillStrip
          index={`FWD-${String(fwd.id).padStart(3, "0")}`}
          origin="FORWARDER DOSSIER"
          destination="MNL · BAESA 1106"
          modeTag={`SCORE ${q?.compliance_score ?? 0}/100`}
        />

        {/* Header */}
        <div className="flex items-start justify-between gap-4 border-b border-rule px-6 py-4">
          <div className="min-w-0 space-y-1.5">
            <div className="flex flex-wrap items-center gap-2">
              <Building2 className="h-4 w-4 shrink-0 text-harbor" strokeWidth={1.75} />
              <h2 className="truncate text-base font-semibold tracking-tight text-hull">{fwd.company_name}</h2>
              <StateBadge state={fwd.state} />
              {(fwd.service_modes || "")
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
            </div>
            <div className="flex flex-wrap items-center gap-3 font-mono text-[11px] text-ink-muted">
              {fwd.google_rating != null && (
                <span className="inline-flex items-center gap-1 rounded-sm border border-[#F0D48A] bg-[#FEF8E8] px-1.5 py-0.5 text-[10px] font-semibold text-[#9A5B13]">
                  <Star className="h-2.5 w-2.5 fill-current" strokeWidth={1.75} />
                  {fwd.google_rating.toFixed(1)} ({fwd.google_reviews_count ?? 0})
                </span>
              )}
              {fwd.primary_email && <span>{fwd.primary_email}</span>}
              {fwd.whatsapp_number && (
                <span className="inline-flex items-center gap-1 rounded-sm border border-[#B7DFC9] bg-[#ECF7F1] px-1.5 py-0.5 text-[10px] font-semibold text-[#157347]">
                  <a
                    href={`https://wa.me/${fwd.whatsapp_number.replace(/\D/g, "")}`}
                    target="_blank"
                    rel="noreferrer"
                    className="hover:underline"
                    title="Open WhatsApp chat"
                  >
                    WA {fwd.whatsapp_number}
                  </a>
                  <button
                    onClick={() => copyContactVal("WhatsApp", fwd.whatsapp_number!)}
                    className="ml-0.5 rounded hover:text-hull"
                    title="Copy WhatsApp number"
                  >
                    {copiedContact === "WhatsApp" ? <Check className="h-2.5 w-2.5" /> : <Copy className="h-2.5 w-2.5" />}
                  </button>
                </span>
              )}
              {fwd.viber_number && (
                <span className="inline-flex items-center gap-1 rounded-sm border border-[#D4C4F4] bg-[#F5F0FF] px-1.5 py-0.5 text-[10px] font-semibold text-[#5B21B6]">
                  <a
                    href={`viber://chat?number=%2B${fwd.viber_number.replace(/\D/g, "")}`}
                    className="hover:underline"
                    title="Open in Viber Desktop"
                  >
                    VIBER {fwd.viber_number}
                  </a>
                  <button
                    onClick={() => copyContactVal("Viber", fwd.viber_number!)}
                    className="ml-0.5 rounded hover:text-hull"
                    title="Copy Viber number"
                  >
                    {copiedContact === "Viber" ? <Check className="h-2.5 w-2.5" /> : <Copy className="h-2.5 w-2.5" />}
                  </button>
                </span>
              )}
              {fwd.phone_numbers && fwd.phone_numbers.length > 0 && (
                <span className="inline-flex items-center gap-1 rounded-sm border border-rule bg-paper px-1.5 py-0.5 text-[10px] font-semibold text-hull">
                  <span>TEL {fwd.phone_numbers[0]}</span>
                  <button
                    onClick={() => copyContactVal("Phone", fwd.phone_numbers[0])}
                    className="ml-0.5 rounded hover:text-harbor"
                    title="Copy phone number"
                  >
                    {copiedContact === "Phone" ? <Check className="h-2.5 w-2.5" /> : <Copy className="h-2.5 w-2.5" />}
                  </button>
                </span>
              )}
              {fwd.wechat_id && <span>WX {fwd.wechat_id}</span>}
              {fwd.telegram_handle && <span>TG {fwd.telegram_handle}</span>}
              {fwd.fb_thread_id && (
                <a
                  href={`https://www.facebook.com/messages/t/${fwd.fb_thread_id}`}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 font-semibold text-[#157347] hover:underline"
                >
                  Open Messenger Thread
                  <ExternalLink className="h-3 w-3" strokeWidth={1.75} />
                </a>
              )}
              {fwd.website_url && (
                <a
                  href={fwd.website_url}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 font-semibold text-harbor hover:underline"
                >
                  {fwd.domain === "facebook.com" ? "Open FB Page" : "Open Website"}
                  <ExternalLink className="h-3 w-3" strokeWidth={1.75} />
                </a>
              )}
            </div>
            {fwd.maps_address && (
              <div className="flex items-center gap-1 text-[11px] text-ink-muted">
                <MapPin className="h-3 w-3 shrink-0 text-ink-subtle" strokeWidth={1.75} />
                <span>{fwd.maps_address}</span>
              </div>
            )}
            {(fwd.fb_outreach_status || fwd.wa_status) && (
              <div className="flex flex-wrap items-center gap-2 pt-0.5 font-mono text-[10px]">
                {fwd.fb_outreach_status && (
                  <span className="rounded-sm border border-rule bg-paper px-1.5 py-0.5 text-ink-muted">
                    FB Proof: <strong className="text-hull">{fwd.fb_outreach_status}</strong>
                    {fwd.fb_outreach_reason ? ` — ${fwd.fb_outreach_reason}` : ""}
                  </span>
                )}
                {fwd.wa_status && (
                  <span className="rounded-sm border border-[#B7DFC9] bg-[#ECF7F1] px-1.5 py-0.5 font-semibold text-[#157347]">
                    WA: {fwd.wa_status}
                    {fwd.wa_sent_number ? ` (${fwd.wa_sent_number})` : ""}
                  </span>
                )}
              </div>
            )}
          </div>
          <div className="flex shrink-0 items-center gap-1.5">
            <button
              onClick={() => {
                if (confirm(`Delete ${fwd.company_name}?`)) deleteMut.mutate();
              }}
              className="rounded-sm p-2 text-ink-subtle transition hover:bg-[#FEF2F2] hover:text-[#B42318]"
              title="Delete forwarder"
              aria-label="Delete forwarder"
            >
              <Trash2 className="h-4 w-4" strokeWidth={1.75} />
            </button>
            <button
              onClick={onClose}
              className="rounded-sm p-2 text-ink-subtle transition hover:bg-recessed hover:text-hull"
              aria-label="Close drawer"
            >
              <X className="h-5 w-5" strokeWidth={1.75} />
            </button>
          </div>
        </div>

        {/* Action Toolbar */}
        <div className="flex flex-wrap items-center gap-2 border-b border-rule bg-paper/70 px-6 py-3">
          {fwd.primary_email && (
            <>
              <button
                onClick={() => outreachMut.mutate()}
                disabled={outreachMut.isPending}
                className="manifest-btn-primary !min-h-[32px] !py-1"
              >
                <Mail className="h-3.5 w-3.5" strokeWidth={1.75} />
                Send Bilingual Email
              </button>
              <button
                onClick={() => whMut.mutate()}
                disabled={whMut.isPending}
                className="manifest-btn-secondary !min-h-[32px] !py-1"
              >
                <Warehouse className="h-3.5 w-3.5" strokeWidth={1.75} />
                Request Warehouses (Step 4)
              </button>
            </>
          )}
          <button
            onClick={() => draftMut.mutate()}
            disabled={draftMut.isPending}
            className="manifest-btn-secondary !min-h-[32px] !py-1"
          >
            <Send className="h-3.5 w-3.5" strokeWidth={1.75} />
            Generate Assisted Draft
          </button>
          {fwd.domain === "facebook.com" && (
            <button onClick={openMessengerWithCopy} className="manifest-btn-dark !min-h-[32px] !py-1">
              <MessageCircle className="h-3.5 w-3.5" strokeWidth={1.75} />
              Copy & Open FB Messenger
            </button>
          )}
          <button
            onClick={() => {
              setContactForm({
                primary_email: fwd.primary_email || "",
                whatsapp_number: fwd.whatsapp_number || "",
                viber_number: fwd.viber_number || "",
                wechat_id: fwd.wechat_id || "",
                telegram_handle: fwd.telegram_handle || "",
                website_url: fwd.website_url || "",
              });
              setEditingContact((v) => !v);
            }}
            className="manifest-btn-secondary !min-h-[32px] !py-1"
          >
            <Pencil className="h-3.5 w-3.5" strokeWidth={1.75} /> Edit Contact
          </button>
          <button onClick={() => setShowPaste(true)} className="manifest-btn-primary !min-h-[32px] !py-1">
            <MessageSquarePlus className="h-3.5 w-3.5" strokeWidth={1.75} />
            Paste Reply / Rate Card
          </button>
        </div>

        {feedback && (
          <div className="border-b border-harbor-border bg-harbor-tint px-6 py-2 font-mono text-[11px] font-medium text-harbor">
            {feedback}
          </div>
        )}

        {/* Scrollable Body */}
        <div className="flex-1 space-y-6 overflow-y-auto p-6">
          {editingContact && (
            <div className="space-y-3 rounded-md border border-rule bg-paper p-4">
              <div className="manifest-kicker">EDIT FORWARDER CONTACTS</div>
              <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                <div>
                  <label className="manifest-label">Email</label>
                  <input
                    value={contactForm.primary_email}
                    onChange={(e) => setContactForm({ ...contactForm, primary_email: e.target.value })}
                    placeholder="sales@forwarder.com"
                    className="manifest-input font-mono"
                  />
                </div>
                <div>
                  <label className="manifest-label">WhatsApp (+63 / +86)</label>
                  <input
                    value={contactForm.whatsapp_number}
                    onChange={(e) => setContactForm({ ...contactForm, whatsapp_number: e.target.value })}
                    placeholder="+63 / +86..."
                    className="manifest-input font-mono"
                  />
                </div>
                <div>
                  <label className="manifest-label">Viber (+63 / +86)</label>
                  <input
                    value={contactForm.viber_number}
                    onChange={(e) => setContactForm({ ...contactForm, viber_number: e.target.value })}
                    placeholder="+639..."
                    className="manifest-input font-mono"
                  />
                </div>
                <div>
                  <label className="manifest-label">WeChat ID</label>
                  <input
                    value={contactForm.wechat_id}
                    onChange={(e) => setContactForm({ ...contactForm, wechat_id: e.target.value })}
                    placeholder="wx_id"
                    className="manifest-input font-mono"
                  />
                </div>
                <div>
                  <label className="manifest-label">Telegram (@handle)</label>
                  <input
                    value={contactForm.telegram_handle}
                    onChange={(e) => setContactForm({ ...contactForm, telegram_handle: e.target.value })}
                    placeholder="@handle"
                    className="manifest-input font-mono"
                  />
                </div>
                <div className="sm:col-span-2">
                  <label className="manifest-label">Website / FB Page URL</label>
                  <input
                    value={contactForm.website_url}
                    onChange={(e) => setContactForm({ ...contactForm, website_url: e.target.value })}
                    placeholder="https://..."
                    className="manifest-input font-mono"
                  />
                </div>
              </div>
              <div className="flex justify-end gap-2">
                <button
                  onClick={() => setEditingContact(false)}
                  className="manifest-btn-secondary !min-h-[32px] !py-1"
                >
                  Cancel
                </button>
                <button
                  onClick={() => updateContactMut.mutate()}
                  disabled={updateContactMut.isPending}
                  className="manifest-btn-primary !min-h-[32px] !py-1"
                >
                  Save Contacts
                </button>
              </div>
            </div>
          )}

          {/* Assisted Draft */}
          {draft && (
            <div className="rounded-md border border-harbor-border bg-harbor-tint/45 p-4">
              <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                <span className="font-mono text-[10px] font-semibold uppercase tracking-wider text-harbor">
                  ASSISTED DRAFT · {draft.stage} ({draft.language})
                </span>
                <div className="flex flex-wrap items-center gap-1.5">
                  <button onClick={copyDraft} className="manifest-btn-secondary !min-h-[30px] !py-1">
                    {copied ? (
                      <Check className="h-3.5 w-3.5 text-[#157347]" strokeWidth={1.75} />
                    ) : (
                      <Copy className="h-3.5 w-3.5" strokeWidth={1.75} />
                    )}
                    {copied ? "Copied" : "Copy"}
                  </button>
                  {draft.whatsapp_url && (
                    <a
                      href={draft.whatsapp_url}
                      target="_blank"
                      rel="noreferrer"
                      className="manifest-btn-primary !min-h-[30px] !py-1"
                    >
                      WhatsApp
                    </a>
                  )}
                  {draft.telegram_url && (
                    <a
                      href={draft.telegram_url}
                      target="_blank"
                      rel="noreferrer"
                      className="manifest-btn-secondary !min-h-[30px] !py-1"
                    >
                      Telegram
                    </a>
                  )}
                  <button
                    onClick={() => markSentMut.mutate("whatsapp")}
                    className="manifest-btn-dark !min-h-[30px] !py-1"
                  >
                    Mark Sent
                  </button>
                </div>
              </div>
              <pre className="max-h-56 overflow-y-auto whitespace-pre-wrap rounded-sm border border-rule bg-ledger p-3 font-sans text-xs leading-relaxed text-hull">
                {draft.message_text}
              </pre>
            </div>
          )}

          {/* Structured Quote Ledger */}
          {q && (
            <div className="manifest-panel overflow-hidden">
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-rule px-5 py-3.5">
                <div className="max-w-[60ch]">
                  <div className="manifest-kicker">EXTRACTED QUOTE LEDGER</div>
                  {q.ai_summary_en && <p className="mt-1 text-xs leading-relaxed text-ink-muted">{q.ai_summary_en}</p>}
                </div>
                <div className="text-right">
                  <div className="font-mono text-2xl font-semibold text-hull">
                    {q.compliance_score}
                    <span className="text-xs font-normal text-ink-subtle">/100</span>
                  </div>
                  <div className="font-mono text-[10px] uppercase text-ink-subtle">Compliance</div>
                </div>
              </div>

              <div className="grid grid-cols-2 divide-y divide-rule text-xs sm:grid-cols-3 sm:divide-x">
                <div className="p-4">
                  <div className="manifest-kicker">LCL / CBM</div>
                  <div className="mt-1 font-mono text-sm font-semibold text-hull">
                    {q.lcl_rate_per_cbm ? `${q.lcl_currency || ""} ${q.lcl_rate_per_cbm}`.trim() : "—"}
                  </div>
                  <div className="mt-2">
                    <FlagBadge flag={q.flags?.lcl_pro_rata} label={`PRO-RATA: ${q.lcl_pro_rata_status.toUpperCase()}`} />
                  </div>
                </div>
                <div className="p-4">
                  <div className="manifest-kicker">AIRFREIGHT / KG</div>
                  <div className="mt-1 font-mono text-sm font-semibold text-hull">
                    {q.air_rate_per_kg ? `${q.air_currency || ""} ${q.air_rate_per_kg}`.trim() : "—"}
                  </div>
                  <div className="mt-1 font-mono text-[11px] text-ink-muted">
                    DIV {q.air_volumetric_divisor || "—"}
                  </div>
                  {(q.fcl_20ft_rate || q.fcl_40ft_rate || q.fcl_40hq_rate) && (
                    <div className="mt-1 font-mono text-[10px] text-harbor">
                      FCL {[q.fcl_20ft_rate, q.fcl_40ft_rate, q.fcl_40hq_rate].filter(Boolean).join(" / ")}
                    </div>
                  )}
                </div>
                <div className="p-4">
                  <div className="manifest-kicker">SCHEDULE & TRANSIT</div>
                  <div className="mt-1 font-mono text-sm font-semibold text-hull">{q.containers_per_week || "—"}</div>
                  <div className="mt-1 font-mono text-[11px] text-ink-muted">
                    SEA {q.lcl_transit_days || "—"} · AIR {q.air_transit_days || "—"}
                  </div>
                </div>
                <div className="p-4">
                  <div className="manifest-kicker">FRAGILE TAPE</div>
                  <div className="mt-2">
                    <FlagBadge flag={q.flags?.fragile_tape} label={q.fragile_tape_status.toUpperCase()} />
                  </div>
                  {q.fragile_tape_notes && <div className="mt-1 text-[11px] text-ink-muted">{q.fragile_tape_notes}</div>}
                </div>
                <div className="p-4">
                  <div className="manifest-kicker">INSPECTION (OPTIONAL)</div>
                  <div className="mt-2">
                    <FlagBadge flag={q.flags?.free_inspection} label={q.free_inspection_status.toUpperCase()} />
                  </div>
                  {q.free_inspection_notes && (
                    <div className="mt-1 text-[11px] text-ink-muted">{q.free_inspection_notes}</div>
                  )}
                </div>
                <div className="p-4">
                  <div className="manifest-kicker">DDP & COD</div>
                  <div className="mt-2 flex flex-wrap gap-1">
                    <FlagBadge flag={q.flags?.ddp} label={`DDP: ${q.ddp_to_hc_status.toUpperCase()}`} />
                    <FlagBadge flag={q.flags?.cod} label={`COD: ${q.cod_delivery_first_status.toUpperCase()}`} />
                  </div>
                  {q.cod_notes && <div className="mt-1 text-[11px] text-ink-muted">{q.cod_notes}</div>}
                </div>
              </div>

              {/* Step 4 Warehouses */}
              <div className="grid grid-cols-1 divide-y divide-rule border-t border-rule bg-paper/45 sm:grid-cols-2 sm:divide-x sm:divide-y-0">
                <div className="p-4 text-xs">
                  <div className="manifest-kicker">CHINA WAREHOUSE (STEP 4)</div>
                  <p className="mt-1 text-hull">{q.china_warehouse_address || "Not provided yet"}</p>
                  {(q.china_contact_person || q.china_contact_number) && (
                    <p className="mt-1 font-mono text-[11px] text-ink-muted">
                      {q.china_contact_person} {q.china_contact_number}
                    </p>
                  )}
                </div>
                <div className="p-4 text-xs">
                  <div className="manifest-kicker">PHILIPPINES WAREHOUSE & CONTACT (STEP 4)</div>
                  <p className="mt-1 text-hull">{q.ph_warehouse_address || "Not provided yet"}</p>
                  <p className="mt-1 font-mono text-[11px] font-semibold text-harbor">
                    {q.ph_contact_person || "No contact name"} · {q.ph_contact_number || "No number"}
                  </p>
                </div>
              </div>
            </div>
          )}

          {/* Conversation History */}
          <div>
            <div className="mb-3 flex items-center justify-between">
              <h3 className="text-sm font-semibold text-hull">
                Conversation Log <span className="font-mono text-xs text-ink-subtle">({fwd.messages?.length ?? 0})</span>
              </h3>
            </div>
            {!fwd.messages || fwd.messages.length === 0 ? (
              <div className="rounded-md border border-dashed border-[#C8C8C0] bg-paper p-6 text-center text-xs text-ink-muted">
                No messages logged yet. Send an initial inquiry or click{" "}
                <strong className="text-hull">Paste Reply / Rate Card</strong> above.
              </div>
            ) : (
              <div className="space-y-3">
                {fwd.messages.map((m) => (
                  <div
                    key={m.id}
                    className={`rounded-md border p-4 text-xs ${
                      m.direction === "outbound"
                        ? "border-harbor-border bg-harbor-tint/45"
                        : "border-rule bg-ledger"
                    }`}
                  >
                    <div className="mb-2 flex flex-wrap items-center justify-between gap-2 border-b border-rule/70 pb-1.5 font-mono text-[10px] text-ink-muted">
                      <span className="font-semibold uppercase text-hull">
                        {m.direction === "outbound" ? "AGENT → FORWARDER" : "FORWARDER → AGENT"} ({m.channel}) · {m.status}
                      </span>
                      <span>{new Date(m.created_at).toLocaleString()}</span>
                    </div>
                    {m.subject && <div className="mb-1.5 font-semibold text-hull">{m.subject}</div>}
                    {m.direction === "inbound" && m.body_english && m.body_english !== m.body_original ? (
                      <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                        <div className="rounded-sm border border-rule bg-paper/60 p-2.5">
                          <div className="mb-1 font-mono text-[10px] font-semibold uppercase text-harbor">
                            English Translation
                          </div>
                          <div className="whitespace-pre-wrap leading-relaxed text-hull">{m.body_english}</div>
                        </div>
                        <div className="rounded-sm border border-rule bg-ledger p-2.5">
                          <div className="mb-1 font-mono text-[10px] font-semibold uppercase text-ink-subtle">
                            Original Message
                          </div>
                          <div className="whitespace-pre-wrap leading-relaxed text-ink-muted">{m.body_original}</div>
                        </div>
                      </div>
                    ) : (
                      <div className="whitespace-pre-wrap leading-relaxed text-hull">{m.body_original}</div>
                    )}
                    {m.attachments && m.attachments.length > 0 && (
                      <div className="mt-2.5 flex flex-wrap gap-2">
                        {m.attachments.map((a, i) => (
                          <span
                            key={i}
                            className="inline-flex items-center gap-1.5 rounded-sm border border-rule bg-paper px-2 py-1 font-mono text-[11px] text-hull"
                          >
                            <Paperclip className="h-3 w-3 text-ink-subtle" strokeWidth={1.75} />
                            {a.filename}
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
