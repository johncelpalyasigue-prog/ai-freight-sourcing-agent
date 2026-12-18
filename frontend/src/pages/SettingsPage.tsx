import React, { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bot, CheckCircle2, KeyRound, Mail, MessageSquare, Package, QrCode, Save, Search, Send, Shield, XCircle } from "lucide-react";
import { api, AppSettings, Campaign } from "../api/client";
import { WaybillStrip } from "../components/WaybillStrip";

export const SettingsPage: React.FC = () => {
  const qc = useQueryClient();
  const { data: settings } = useQuery({ queryKey: ["settings"], queryFn: api.getSettings });
  const { data: campaign } = useQuery({ queryKey: ["campaign"], queryFn: api.getActiveCampaign });
  const { data: waStatus, refetch: refetchWaStatus } = useQuery({
    queryKey: ["wa-status"],
    queryFn: api.getWhatsAppStatus,
    refetchInterval: 15000,
  });

  const [form, setForm] = useState<Partial<AppSettings>>({});
  const [campForm, setCampForm] = useState<Partial<Campaign>>({});
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [testResult, setTestResult] = useState<{ ok: boolean; text: string } | null>(null);

  useEffect(() => {
    if (settings) setForm(settings);
  }, [settings]);

  useEffect(() => {
    if (campaign) setCampForm(campaign);
  }, [campaign]);

  const saveSettingsMut = useMutation({
    mutationFn: () => api.updateSettings(form),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["settings"] });
      qc.invalidateQueries({ queryKey: ["stats"] });
      setStatusMsg("Settings saved successfully.");
      setTimeout(() => setStatusMsg(null), 3500);
    },
  });

  const saveCampMut = useMutation({
    mutationFn: () => api.updateCampaign(campaign!.id, campForm),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["campaign"] });
      qc.invalidateQueries({ queryKey: ["stats"] });
      setStatusMsg("Campaign logistics profile updated.");
      setTimeout(() => setStatusMsg(null), 3500);
    },
  });

  const testLlmMut = useMutation({
    mutationFn: async () => {
      await api.updateSettings(form);
      return api.testLlm();
    },
    onSuccess: (r) =>
      setTestResult({
        ok: Boolean(r.ok),
        text: r.ok ? `Qwen Connected (${r.model}): "${r.reply}"` : `Qwen Error: ${r.error}`,
      }),
  });

  const testEmailMut = useMutation({
    mutationFn: async () => {
      await api.updateSettings(form);
      return api.testEmail();
    },
    onSuccess: (r) =>
      setTestResult({
        ok: Boolean(r.ok),
        text: r.ok
          ? "SMTP & IMAP connection verified."
          : `Email Test Failed (SMTP=${r.smtp_ok}, IMAP=${r.imap_ok}): ${r.error}`,
      }),
  });

  const testTgMut = useMutation({
    mutationFn: async () => {
      await api.updateSettings(form);
      return api.testTelegram();
    },
    onSuccess: (r) =>
      setTestResult({
        ok: Boolean(r.ok),
        text: r.ok ? "Telegram test alert delivered." : `Telegram Error: ${r.error}`,
      }),
  });

  const testTwoCaptchaMut = useMutation({
    mutationFn: async () => {
      await api.updateSettings(form);
      return api.testTwoCaptcha();
    },
    onSuccess: (r) =>
      setTestResult({
        ok: Boolean(r.ok),
        text: r.ok
          ? `2Captcha connected — balance $${Number(r.balance ?? 0).toFixed(4)}`
          : `2Captcha Error: ${r.error}`,
      }),
    onError: (e: Error) => setTestResult({ ok: false, text: `2Captcha Error: ${e.message}` }),
  });

  const syncBlocklistMut = useMutation({
    mutationFn: () => api.syncWorkmateBlocklist("both", true),
    onSuccess: () => {
      setTestResult({
        ok: true,
        text: "Started Passive Workmate Sidebar Blocklist Sync (FB + Alibaba, 0 clicks / 0 Seen).",
      });
    },
    onError: (e: Error) => setTestResult({ ok: false, text: `Sync Error: ${e.message}` }),
  });

  const waConnectQrMut = useMutation({
    mutationFn: () => api.connectWhatsAppQR(),
    onSuccess: () => {
      setTestResult({
        ok: true,
        text: "Opened dedicated WhatsApp Web Chrome window — scan the QR code with your dedicated WhatsApp phone.",
      });
      setTimeout(() => refetchWaStatus(), 5000);
    },
    onError: (e: Error) => setTestResult({ ok: false, text: `WA QR Error: ${e.message}` }),
  });

  const waRunBatchMut = useMutation({
    mutationFn: () => api.runWhatsAppBatch(Math.min(5, form.wa_daily_limit ?? 12), true, false),
    onSuccess: (r) => {
      setTestResult({
        ok: true,
        text: `Started WhatsApp Web 1-Shot Batch (up to ${r.max_sends} leads, background Chrome, Air+LCL only).`,
      });
      setTimeout(() => refetchWaStatus(), 5000);
    },
    onError: (e: Error) => setTestResult({ ok: false, text: `WA Batch Error: ${e.message}` }),
  });

  return (
    <div className="space-y-6 pb-10 manifest-reveal">
      <div className="flex flex-wrap items-end justify-between gap-3 border-b border-rule pb-4">
        <div>
          <div className="manifest-kicker">06 · SYSTEM & ROUTE CONFIGURATION</div>
          <h1 className="manifest-title mt-1">Settings & Corridor Profile</h1>
          <p className="mt-1 max-w-[65ch] text-xs leading-relaxed text-ink-muted">
            Configure Qwen Cloud API, SMTP/IMAP email, Telegram alerts, discovery providers, guardrails, and Baesa destination specs.
          </p>
        </div>
        <button
          onClick={() => saveSettingsMut.mutate()}
          disabled={saveSettingsMut.isPending}
          className="manifest-btn-primary"
        >
          <Save className="h-4 w-4" strokeWidth={1.75} /> Save All Settings
        </button>
      </div>

      {statusMsg && (
        <div className="flex items-center gap-2 rounded-md border border-[#B7DFC9] bg-[#ECF7F1] px-4 py-2.5 text-xs font-semibold text-[#157347]">
          <CheckCircle2 className="h-4 w-4" strokeWidth={1.75} /> {statusMsg}
        </div>
      )}

      {testResult && (
        <div
          className={`flex items-center gap-2 rounded-md border px-4 py-2.5 font-mono text-xs ${
            testResult.ok
              ? "border-[#B7DFC9] bg-[#ECF7F1] text-[#157347]"
              : "border-[#F5B8B4] bg-[#FEF2F2] text-[#B42318]"
          }`}
        >
          {testResult.ok ? (
            <CheckCircle2 className="h-4 w-4 shrink-0" strokeWidth={1.75} />
          ) : (
            <XCircle className="h-4 w-4 shrink-0" strokeWidth={1.75} />
          )}
          <span>{testResult.text}</span>
        </div>
      )}

      {/* Campaign Logistics Profile */}
      <section className="manifest-panel overflow-hidden">
        <WaybillStrip
          index="WB-06"
          origin="CORRIDOR SPEC"
          destination="BAESA QC 1106"
          modeTag="UNBRANDED LIGHTING"
        />
        <div className="space-y-4 p-5">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-rule pb-3">
            <div className="flex items-center gap-2">
              <Package className="h-4 w-4 text-harbor" strokeWidth={1.75} />
              <h2 className="text-sm font-semibold text-hull">Campaign Cargo & Destination Profile</h2>
            </div>
            <button onClick={() => saveCampMut.mutate()} className="manifest-btn-dark !min-h-[32px] !py-1">
              Save Campaign
            </button>
          </div>

          <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2">
            <div>
              <label htmlFor="camp-product" className="manifest-label">
                Product Name
              </label>
              <input
                id="camp-product"
                value={campForm.product_name || ""}
                onChange={(e) => setCampForm({ ...campForm, product_name: e.target.value })}
                className="manifest-input"
              />
            </div>
            <div>
              <label htmlFor="camp-specs" className="manifest-label">
                Cargo Restrictions / Specs
              </label>
              <input
                id="camp-specs"
                value={campForm.product_specs || ""}
                onChange={(e) => setCampForm({ ...campForm, product_specs: e.target.value })}
                className="manifest-input"
              />
            </div>
            <div>
              <label htmlFor="camp-hubs" className="manifest-label">
                Preferred China Warehouse Hubs
              </label>
              <input
                id="camp-hubs"
                value={campForm.preferred_china_hubs || ""}
                onChange={(e) => setCampForm({ ...campForm, preferred_china_hubs: e.target.value })}
                className="manifest-input"
              />
            </div>
            <div>
              <label htmlFor="camp-dest-name" className="manifest-label">
                PH Destination Label
              </label>
              <input
                id="camp-dest-name"
                value={campForm.ph_destination_name || ""}
                onChange={(e) => setCampForm({ ...campForm, ph_destination_name: e.target.value })}
                className="manifest-input"
              />
            </div>
            <div className="sm:col-span-2">
              <label htmlFor="camp-dest-addr" className="manifest-label">
                PH Receiving Warehouse Address (Baesa, Quezon City)
              </label>
              <input
                id="camp-dest-addr"
                value={campForm.ph_destination_address || ""}
                onChange={(e) => setCampForm({ ...campForm, ph_destination_address: e.target.value })}
                className="manifest-input"
              />
            </div>
          </div>
        </div>
      </section>

      {/* Qwen Cloud API */}
      <section className="manifest-panel space-y-4 p-5">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-rule pb-3">
          <div className="flex items-center gap-2">
            <Bot className="h-4 w-4 text-harbor" strokeWidth={1.75} />
            <h2 className="text-sm font-semibold text-hull">AI Engine — Qwen Cloud API</h2>
          </div>
          <button
            onClick={() => testLlmMut.mutate()}
            disabled={testLlmMut.isPending}
            className="manifest-btn-secondary !min-h-[32px] !py-1"
          >
            Test Qwen Connection
          </button>
        </div>
        <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-3">
          <div>
            <label htmlFor="llm-url" className="manifest-label">
              Base URL (OpenAI Compatible)
            </label>
            <input
              id="llm-url"
              value={form.llm_base_url || ""}
              onChange={(e) => setForm({ ...form, llm_base_url: e.target.value })}
              placeholder="https://dashscope-intl.aliyuncs.com/compatible-mode/v1"
              className="manifest-input font-mono"
            />
          </div>
          <div>
            <label htmlFor="llm-model" className="manifest-label">
              Model Name (Non-Thinking)
            </label>
            <input
              id="llm-model"
              value={form.llm_model || ""}
              onChange={(e) => setForm({ ...form, llm_model: e.target.value })}
              placeholder="qwen3.8-flash"
              className="manifest-input font-mono"
            />
          </div>
          <div>
            <label htmlFor="llm-key" className="manifest-label">
              API Key
            </label>
            <input
              id="llm-key"
              type="password"
              value={form.llm_api_key || ""}
              onChange={(e) => setForm({ ...form, llm_api_key: e.target.value })}
              placeholder="sk-..."
              className="manifest-input font-mono"
            />
          </div>
        </div>
      </section>

      {/* Email SMTP / IMAP */}
      <section className="manifest-panel space-y-4 p-5">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-rule pb-3">
          <div className="flex items-center gap-2">
            <Mail className="h-4 w-4 text-harbor" strokeWidth={1.75} />
            <h2 className="text-sm font-semibold text-hull">Autonomous Email (SMTP & IMAP)</h2>
          </div>
          <button
            onClick={() => testEmailMut.mutate()}
            disabled={testEmailMut.isPending}
            className="manifest-btn-secondary !min-h-[32px] !py-1"
          >
            Test SMTP & IMAP
          </button>
        </div>
        <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-3">
          <div>
            <label htmlFor="em-addr" className="manifest-label">
              Email Address
            </label>
            <input
              id="em-addr"
              value={form.email_address || ""}
              onChange={(e) => setForm({ ...form, email_address: e.target.value })}
              placeholder="procurement@company.com"
              className="manifest-input font-mono"
            />
          </div>
          <div>
            <label htmlFor="em-pass" className="manifest-label">
              App Password / SMTP Password
            </label>
            <input
              id="em-pass"
              type="password"
              value={form.email_password || ""}
              onChange={(e) => setForm({ ...form, email_password: e.target.value })}
              placeholder="16-char App Password"
              className="manifest-input font-mono"
            />
          </div>
          <div>
            <label htmlFor="em-name" className="manifest-label">
              Sender Display Name
            </label>
            <input
              id="em-name"
              value={form.sender_name || ""}
              onChange={(e) => setForm({ ...form, sender_name: e.target.value })}
              className="manifest-input"
            />
          </div>
          <div>
            <label htmlFor="smtp-host" className="manifest-label">
              SMTP Host
            </label>
            <input
              id="smtp-host"
              value={form.smtp_host || ""}
              onChange={(e) => setForm({ ...form, smtp_host: e.target.value })}
              className="manifest-input font-mono"
            />
          </div>
          <div>
            <label htmlFor="smtp-port" className="manifest-label">
              SMTP Port
            </label>
            <input
              id="smtp-port"
              type="number"
              value={form.smtp_port ?? 587}
              onChange={(e) => setForm({ ...form, smtp_port: Number(e.target.value) })}
              className="manifest-input font-mono"
            />
          </div>
          <div>
            <label htmlFor="imap-host" className="manifest-label">
              IMAP Host : Port
            </label>
            <div className="flex gap-2">
              <input
                id="imap-host"
                value={form.imap_host || ""}
                onChange={(e) => setForm({ ...form, imap_host: e.target.value })}
                className="manifest-input flex-1 font-mono"
              />
              <input
                type="number"
                value={form.imap_port ?? 993}
                onChange={(e) => setForm({ ...form, imap_port: Number(e.target.value) })}
                aria-label="IMAP Port"
                className="manifest-input !w-20 font-mono"
              />
            </div>
          </div>
        </div>
      </section>

      {/* Telegram Alerts + Discovery Provider + Guardrails */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <section className="manifest-panel space-y-3.5 p-5 lg:col-span-6">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-rule pb-3">
            <div className="flex items-center gap-2">
              <Send className="h-4 w-4 text-harbor" strokeWidth={1.75} />
              <h2 className="text-sm font-semibold text-hull">Telegram Boss Alerts</h2>
            </div>
            <button onClick={() => testTgMut.mutate()} className="manifest-btn-secondary !min-h-[32px] !py-1">
              Send Test Alert
            </button>
          </div>
          <div>
            <label htmlFor="tg-token" className="manifest-label">
              Bot Token (from @BotFather)
            </label>
            <input
              id="tg-token"
              type="password"
              value={form.telegram_bot_token || ""}
              onChange={(e) => setForm({ ...form, telegram_bot_token: e.target.value })}
              className="manifest-input font-mono"
            />
          </div>
          <div>
            <label htmlFor="tg-chat" className="manifest-label">
              Boss / Group Chat ID
            </label>
            <input
              id="tg-chat"
              value={form.telegram_chat_id || ""}
              onChange={(e) => setForm({ ...form, telegram_chat_id: e.target.value })}
              className="manifest-input font-mono"
            />
          </div>
          <label className="flex cursor-pointer items-center gap-2 text-xs text-hull">
            <input
              type="checkbox"
              checked={Boolean(form.telegram_enabled)}
              onChange={(e) => setForm({ ...form, telegram_enabled: e.target.checked })}
              className="h-3.5 w-3.5 rounded-sm border-rule accent-[#0F6B6B]"
            />
            Send instant Telegram alerts on completed quotes & human escalations
          </label>
        </section>

        <div className="space-y-5 lg:col-span-6">
          <section className="manifest-panel space-y-3.5 p-5">
            <div className="flex items-center gap-2 border-b border-rule pb-3">
              <Search className="h-4 w-4 text-harbor" strokeWidth={1.75} />
              <h2 className="text-sm font-semibold text-hull">Discovery Provider</h2>
            </div>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label htmlFor="disc-prov" className="manifest-label">
                  Provider
                </label>
                <select
                  id="disc-prov"
                  value={form.search_provider || "duckduckgo"}
                  onChange={(e) => setForm({ ...form, search_provider: e.target.value })}
                  className="manifest-input"
                >
                  <option value="duckduckgo">DuckDuckGo (Zero API Key)</option>
                  <option value="serper">Serper.dev (Google Search API)</option>
                  <option value="tavily">Tavily Search API</option>
                </select>
              </div>
              <div>
                <label htmlFor="disc-key" className="manifest-label">
                  Optional Search API Key
                </label>
                <input
                  id="disc-key"
                  type="password"
                  value={form.search_api_key || ""}
                  onChange={(e) => setForm({ ...form, search_api_key: e.target.value })}
                  placeholder="Blank for Zero-API"
                  className="manifest-input font-mono"
                />
              </div>
            </div>
          </section>

          <section className="manifest-panel space-y-3.5 p-5">
            <div className="flex items-center gap-2 border-b border-rule pb-3">
              <Shield className="h-4 w-4 text-harbor" strokeWidth={1.75} />
              <h2 className="text-sm font-semibold text-hull">Outreach & Shared-Account Guardrails</h2>
            </div>
            <div className="space-y-2.5 rounded-md border border-rule bg-[#F7F9FA] p-3">
              <label className="flex cursor-pointer items-start gap-2 text-xs text-hull">
                <input
                  type="checkbox"
                  checked={form.one_shot_outreach_only ?? true}
                  onChange={(e) => setForm({ ...form, one_shot_outreach_only: e.target.checked })}
                  className="mt-0.5 h-3.5 w-3.5 rounded-sm border-rule accent-[#0F6B6B]"
                />
                <span>
                  <strong>One-Shot Outreach Only (Air + LCL):</strong> Send max 1 self-contained inquiry per brand-new forwarder, then stop completely (zero auto-replies, closings, nudges, or follow-ups).
                </span>
              </label>
              <label className="flex cursor-pointer items-start gap-2 text-xs text-hull">
                <input
                  type="checkbox"
                  checked={form.inbox_watcher_enabled ?? false}
                  onChange={(e) => setForm({ ...form, inbox_watcher_enabled: e.target.checked })}
                  className="mt-0.5 h-3.5 w-3.5 rounded-sm border-rule accent-[#0F6B6B]"
                />
                <span>
                  <strong>Inbox Watchers (Keep OFF for Shared Workmate Accounts):</strong> When OFF, bot never opens FB Messenger or Alibaba Message Center (protects workmate&apos;s unread badges &amp; live chats).
                </span>
              </label>
              <div className="grid grid-cols-2 gap-3 border-t border-rule/70 pt-2.5">
                <div>
                  <label htmlFor="active-start" className="manifest-label">
                    Active Hours Start (PHT 0–23)
                  </label>
                  <input
                    id="active-start"
                    type="number"
                    min={0}
                    max={23}
                    value={form.active_hours_start ?? 9}
                    onChange={(e) => setForm({ ...form, active_hours_start: Math.max(0, Math.min(23, Number(e.target.value))) })}
                    className="manifest-input font-mono"
                  />
                </div>
                <div>
                  <label htmlFor="active-end" className="manifest-label">
                    Active Hours End (PHT 0–23)
                  </label>
                  <input
                    id="active-end"
                    type="number"
                    min={0}
                    max={23}
                    value={form.active_hours_end ?? 20}
                    onChange={(e) => setForm({ ...form, active_hours_end: Math.max(0, Math.min(23, Number(e.target.value))) })}
                    className="manifest-input font-mono"
                  />
                </div>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-2 border-t border-rule/70 pt-2.5">
                <span className="text-[11px] text-ink-muted">
                  Import existing workmate chats from FB &amp; Alibaba left sidebars (0 clicks, 0 Seen):
                </span>
                <button
                  onClick={() => syncBlocklistMut.mutate()}
                  disabled={syncBlocklistMut.isPending}
                  className="manifest-btn-secondary !min-h-[30px] !py-1 text-[11px]"
                >
                  Sync Workmate Chats Blocklist
                </button>
              </div>
            </div>
            <div className="grid grid-cols-3 gap-3">
              <div>
                <label htmlFor="guard-cap" className="manifest-label">
                  Daily Cap
                </label>
                <input
                  id="guard-cap"
                  type="number"
                  value={form.daily_email_limit ?? 20}
                  onChange={(e) => setForm({ ...form, daily_email_limit: Number(e.target.value) })}
                  className="manifest-input font-mono"
                />
              </div>
              <div>
                <label htmlFor="guard-fu" className="manifest-label">
                  Max Follow-Ups
                </label>
                <input
                  id="guard-fu"
                  type="number"
                  value={form.max_followups ?? 2}
                  onChange={(e) => setForm({ ...form, max_followups: Number(e.target.value) })}
                  className="manifest-input font-mono"
                />
              </div>
              <div>
                <label htmlFor="guard-delay" className="manifest-label">
                  Delay (Hrs)
                </label>
                <input
                  id="guard-delay"
                  type="number"
                  value={form.followup_delay_hours ?? 48}
                  onChange={(e) => setForm({ ...form, followup_delay_hours: Number(e.target.value) })}
                  className="manifest-input font-mono"
                />
              </div>
            </div>
          </section>

          <section className="manifest-panel space-y-3.5 p-5">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-rule pb-3">
              <div className="flex items-center gap-2">
                <MessageSquare className="h-4 w-4 text-[#157347]" strokeWidth={1.75} />
                <h2 className="text-sm font-semibold text-hull">WhatsApp Web 1-Shot Outreach (Dedicated Profile)</h2>
              </div>
              <span
                className={`rounded-sm border px-2 py-0.5 font-mono text-[10px] font-semibold ${
                  waStatus?.qr_connected_at
                    ? "border-[#B7DFC9] bg-[#ECF7F1] text-[#157347]"
                    : "border-[#F0D48A] bg-[#FEF8E8] text-[#9A5B13]"
                }`}
              >
                {waStatus?.qr_connected_at ? "QR SESSION SAVED" : "SCAN QR TO CONNECT"}
              </span>
            </div>

            <div className="space-y-2.5 rounded-md border border-rule bg-[#F7F9FA] p-3">
              <label className="flex cursor-pointer items-start gap-2 text-xs text-hull">
                <input
                  type="checkbox"
                  checked={form.wa_outreach_enabled ?? false}
                  onChange={(e) => setForm({ ...form, wa_outreach_enabled: e.target.checked })}
                  className="mt-0.5 h-3.5 w-3.5 rounded-sm border-rule accent-[#157347]"
                />
                <span>
                  <strong>Enable Scheduled WhatsApp Web 1-Shot Outreach:</strong> Sends max 1 English Air+LCL inquiry per unique number during Active Hours (isolated Chrome profile, auto-skips invalid &amp; existing chats; Viber numbers stay saved in DB &amp; Excel).
                </span>
              </label>

              <div className="grid grid-cols-3 gap-3 border-t border-rule/70 pt-2.5">
                <div>
                  <label htmlFor="wa-cap" className="manifest-label">
                    WA Daily Cap
                  </label>
                  <input
                    id="wa-cap"
                    type="number"
                    min={1}
                    max={60}
                    value={form.wa_daily_limit ?? 12}
                    onChange={(e) => setForm({ ...form, wa_daily_limit: Math.max(1, Math.min(60, Number(e.target.value))) })}
                    className="manifest-input font-mono"
                  />
                </div>
                <div>
                  <label htmlFor="wa-min-delay" className="manifest-label">
                    Min Delay (s)
                  </label>
                  <input
                    id="wa-min-delay"
                    type="number"
                    min={15}
                    max={600}
                    value={form.wa_min_delay_sec ?? 90}
                    onChange={(e) => setForm({ ...form, wa_min_delay_sec: Number(e.target.value) })}
                    className="manifest-input font-mono"
                  />
                </div>
                <div>
                  <label htmlFor="wa-max-delay" className="manifest-label">
                    Max Delay (s)
                  </label>
                  <input
                    id="wa-max-delay"
                    type="number"
                    min={30}
                    max={900}
                    value={form.wa_max_delay_sec ?? 180}
                    onChange={(e) => setForm({ ...form, wa_max_delay_sec: Number(e.target.value) })}
                    className="manifest-input font-mono"
                  />
                </div>
              </div>

              {waStatus && (
                <div className="flex flex-wrap gap-3 border-t border-rule/70 pt-2 font-mono text-[11px] text-ink-muted">
                  <span>Today: <strong className="text-hull">{waStatus.sent_today}/{waStatus.wa_daily_limit}</strong></span>
                  <span>Queue: <strong className="text-hull">{waStatus.eligible_queue}</strong></span>
                  <span>Sent Total: <strong className="text-[#157347]">{waStatus.sent_total}</strong></span>
                  <span>Not on WA: <strong className="text-[#B42318]">{waStatus.not_on_whatsapp_total}</strong></span>
                  {waStatus.last_error && <span className="text-[#B42318]">Alert: {waStatus.last_error}</span>}
                </div>
              )}

              <div className="flex flex-wrap items-center gap-2 border-t border-rule/70 pt-2.5">
                <button
                  onClick={() => waConnectQrMut.mutate()}
                  disabled={waConnectQrMut.isPending}
                  className="manifest-btn-secondary !min-h-[30px] !py-1 text-[11px]"
                >
                  <QrCode className="h-3.5 w-3.5" strokeWidth={1.75} /> Connect WhatsApp QR
                </button>
                <button
                  onClick={() => waRunBatchMut.mutate()}
                  disabled={waRunBatchMut.isPending}
                  className="manifest-btn-primary !min-h-[30px] !py-1 text-[11px]"
                >
                  <Send className="h-3.5 w-3.5" strokeWidth={1.75} /> Run WA Batch Now
                </button>
              </div>
            </div>
          </section>
        </div>
      </div>

      {/* 2Captcha Auto-Solver */}
      <section className="manifest-panel space-y-3.5 p-5">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-rule pb-3">
          <div className="flex items-center gap-2">
            <KeyRound className="h-4 w-4 text-harbor" strokeWidth={1.75} />
            <h2 className="text-sm font-semibold text-hull">2Captcha Auto-Solver (Alibaba CAPTCHA 2.0)</h2>
          </div>
          <button
            onClick={() => testTwoCaptchaMut.mutate()}
            disabled={testTwoCaptchaMut.isPending}
            className="manifest-btn-secondary !min-h-[32px] !py-1"
          >
            Test 2Captcha Connection
          </button>
        </div>
        <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-3">
          <div className="sm:col-span-2">
            <label htmlFor="twocaptcha-key" className="manifest-label">
              API Key (api.2captcha.com)
            </label>
            <input
              id="twocaptcha-key"
              type="password"
              value={form.twocaptcha_api_key || ""}
              onChange={(e) => setForm({ ...form, twocaptcha_api_key: e.target.value })}
              placeholder="32-char 2Captcha API key"
              className="manifest-input font-mono"
            />
          </div>
          <label className="flex cursor-pointer items-start gap-2 self-end pb-1 text-xs text-hull">
            <input
              type="checkbox"
              checked={form.twocaptcha_enabled ?? true}
              onChange={(e) => setForm({ ...form, twocaptcha_enabled: e.target.checked })}
              className="mt-0.5 h-3.5 w-3.5 rounded-sm border-rule accent-[#0F6B6B]"
            />
            <span>
              <strong>Auto-solve verification gates:</strong> scripts ask the backend to solve Alibaba slider/verification gates;
              failures fall back to the existing pause + Telegram alert.
            </span>
          </label>
        </div>
        <p className="text-[11px] leading-relaxed text-ink-muted">
          The API key stays in the backend. Chrome/Playwright scripts call <code className="font-mono">POST /api/twocaptcha/solve</code> and
          inject the returned tokens; login walls are never auto-solved.
        </p>
      </section>
    </div>
  );
};
