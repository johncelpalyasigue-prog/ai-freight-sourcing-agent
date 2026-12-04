import React, { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bot, CheckCircle2, Mail, Package, Save, Search, Shield, Send } from "lucide-react";
import { api, AppSettings, Campaign } from "../api/client";

export const SettingsPage: React.FC = () => {
  const qc = useQueryClient();
  const { data: settings } = useQuery({ queryKey: ["settings"], queryFn: api.getSettings });
  const { data: campaign } = useQuery({ queryKey: ["campaign"], queryFn: api.getActiveCampaign });

  const [form, setForm] = useState<Partial<AppSettings>>({});
  const [campForm, setCampForm] = useState<Partial<Campaign>>({});
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [testResult, setTestResult] = useState<string | null>(null);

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
    onSuccess: (r) => setTestResult(r.ok ? `✅ Qwen Connected (${r.model}): "${r.reply}"` : `❌ Qwen Error: ${r.error}`),
  });

  const testEmailMut = useMutation({
    mutationFn: async () => {
      await api.updateSettings(form);
      return api.testEmail();
    },
    onSuccess: (r) =>
      setTestResult(
        r.ok ? "✅ SMTP & IMAP Connected!" : `❌ Email Test Failed (SMTP=${r.smtp_ok}, IMAP=${r.imap_ok}): ${r.error}`
      ),
  });

  const testTgMut = useMutation({
    mutationFn: async () => {
      await api.updateSettings(form);
      return api.testTelegram();
    },
    onSuccess: (r) => setTestResult(r.ok ? "✅ Telegram test alert sent!" : `❌ Telegram Error: ${r.error}`),
  });

  return (
    <div className="space-y-6 pb-10">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">Settings & Campaign Config</h1>
          <p className="mt-0.5 text-sm text-slate-500">
            Configure Qwen Cloud API, SMTP/IMAP email, Telegram alerts, optional search API, guardrails, and HC Warehouse specs
          </p>
        </div>
        <button
          onClick={() => saveSettingsMut.mutate()}
          disabled={saveSettingsMut.isPending}
          className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700"
        >
          <Save className="h-4 w-4" /> Save All Settings
        </button>
      </div>

      {statusMsg && (
        <div className="flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs font-semibold text-emerald-800">
          <CheckCircle2 className="h-4 w-4" /> {statusMsg}
        </div>
      )}
      {testResult && (
        <div className="rounded-xl border border-slate-200 bg-slate-900 px-4 py-3 font-mono text-xs text-white">
          {testResult}
        </div>
      )}

      {/* Campaign Logistics Profile */}
      <div className="rounded-xl border border-slate-200 bg-white p-5 space-y-4">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Package className="h-5 w-5 text-indigo-600" />
            <h2 className="text-base font-bold text-slate-900">Campaign Cargo & HC Warehouse Profile</h2>
          </div>
          <button
            onClick={() => saveCampMut.mutate()}
            className="rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-800"
          >
            Save Campaign
          </button>
        </div>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">Product Name</label>
            <input
              value={campForm.product_name || ""}
              onChange={(e) => setCampForm({ ...campForm, product_name: e.target.value })}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">Product Restrictions / Specs</label>
            <input
              value={campForm.product_specs || ""}
              onChange={(e) => setCampForm({ ...campForm, product_specs: e.target.value })}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">Preferred China Warehouse Hubs</label>
            <input
              value={campForm.preferred_china_hubs || ""}
              onChange={(e) => setCampForm({ ...campForm, preferred_china_hubs: e.target.value })}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">PH Destination Warehouse Name</label>
            <input
              value={campForm.ph_destination_name || ""}
              onChange={(e) => setCampForm({ ...campForm, ph_destination_name: e.target.value })}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
            />
          </div>
          <div className="sm:col-span-2">
            <label className="mb-1 block text-xs font-semibold text-slate-700">PH HC Warehouse Address / Area</label>
            <input
              value={campForm.ph_destination_address || ""}
              onChange={(e) => setCampForm({ ...campForm, ph_destination_address: e.target.value })}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
            />
          </div>
        </div>
      </div>

      {/* Qwen Cloud API */}
      <div className="rounded-xl border border-slate-200 bg-white p-5 space-y-4">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Bot className="h-5 w-5 text-indigo-600" />
            <h2 className="text-base font-bold text-slate-900">AI Brain — Qwen Cloud API</h2>
          </div>
          <button
            onClick={() => testLlmMut.mutate()}
            disabled={testLlmMut.isPending}
            className="rounded-lg border border-indigo-300 bg-indigo-50 px-3 py-1.5 text-xs font-semibold text-indigo-700 hover:bg-indigo-100"
          >
            Test Qwen Connection
          </button>
        </div>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">Base URL (OpenAI Compatible)</label>
            <input
              value={form.llm_base_url || ""}
              onChange={(e) => setForm({ ...form, llm_base_url: e.target.value })}
              placeholder="https://dashscope-intl.aliyuncs.com/compatible-mode/v1"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-xs"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">Model Name (Non-Thinking)</label>
            <input
              value={form.llm_model || ""}
              onChange={(e) => setForm({ ...form, llm_model: e.target.value })}
              placeholder="qwen3.8-flash"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-xs"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">API Key</label>
            <input
              type="password"
              value={form.llm_api_key || ""}
              onChange={(e) => setForm({ ...form, llm_api_key: e.target.value })}
              placeholder="sk-..."
              className="w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-xs"
            />
          </div>
        </div>
      </div>

      {/* Email SMTP / IMAP */}
      <div className="rounded-xl border border-slate-200 bg-white p-5 space-y-4">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Mail className="h-5 w-5 text-indigo-600" />
            <h2 className="text-base font-bold text-slate-900">Autonomous Email (SMTP & IMAP)</h2>
          </div>
          <button
            onClick={() => testEmailMut.mutate()}
            disabled={testEmailMut.isPending}
            className="rounded-lg border border-indigo-300 bg-indigo-50 px-3 py-1.5 text-xs font-semibold text-indigo-700 hover:bg-indigo-100"
          >
            Test SMTP & IMAP
          </button>
        </div>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">Email Address</label>
            <input
              value={form.email_address || ""}
              onChange={(e) => setForm({ ...form, email_address: e.target.value })}
              placeholder="procurement@company.com"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">App Password / SMTP Password</label>
            <input
              type="password"
              value={form.email_password || ""}
              onChange={(e) => setForm({ ...form, email_password: e.target.value })}
              placeholder="16-char Gmail App Password"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-xs"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">Sender Display Name</label>
            <input
              value={form.sender_name || ""}
              onChange={(e) => setForm({ ...form, sender_name: e.target.value })}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">SMTP Host</label>
            <input
              value={form.smtp_host || ""}
              onChange={(e) => setForm({ ...form, smtp_host: e.target.value })}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-xs"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">SMTP Port</label>
            <input
              type="number"
              value={form.smtp_port ?? 587}
              onChange={(e) => setForm({ ...form, smtp_port: Number(e.target.value) })}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-xs"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">IMAP Host : Port</label>
            <div className="flex gap-2">
              <input
                value={form.imap_host || ""}
                onChange={(e) => setForm({ ...form, imap_host: e.target.value })}
                className="flex-1 rounded-lg border border-slate-300 px-3 py-2 font-mono text-xs"
              />
              <input
                type="number"
                value={form.imap_port ?? 993}
                onChange={(e) => setForm({ ...form, imap_port: Number(e.target.value) })}
                className="w-20 rounded-lg border border-slate-300 px-2 py-2 font-mono text-xs"
              />
            </div>
          </div>
        </div>
      </div>

      {/* Telegram Alerts + Optional Search API + Guardrails */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <div className="rounded-xl border border-slate-200 bg-white p-5 space-y-3">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Send className="h-5 w-5 text-sky-600" />
              <h2 className="text-base font-bold text-slate-900">Telegram Boss Alerts</h2>
            </div>
            <button
              onClick={() => testTgMut.mutate()}
              className="rounded-lg border border-sky-300 bg-sky-50 px-3 py-1.5 text-xs font-semibold text-sky-700 hover:bg-sky-100"
            >
              Send Test Alert
            </button>
          </div>
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">Bot Token (from @BotFather)</label>
            <input
              type="password"
              value={form.telegram_bot_token || ""}
              onChange={(e) => setForm({ ...form, telegram_bot_token: e.target.value })}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-xs"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">Boss / Group Chat ID</label>
            <input
              value={form.telegram_chat_id || ""}
              onChange={(e) => setForm({ ...form, telegram_chat_id: e.target.value })}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-xs"
            />
          </div>
          <label className="flex items-center gap-2 text-xs font-medium text-slate-700">
            <input
              type="checkbox"
              checked={Boolean(form.telegram_enabled)}
              onChange={(e) => setForm({ ...form, telegram_enabled: e.target.checked })}
              className="rounded border-slate-300 text-indigo-600"
            />
            Enable instant Telegram alerts when forwarders complete quotes + warehouse details
          </label>
        </div>

        <div className="space-y-6">
          <div className="rounded-xl border border-slate-200 bg-white p-5 space-y-3">
            <div className="flex items-center gap-2">
              <Search className="h-5 w-5 text-indigo-600" />
              <h2 className="text-base font-bold text-slate-900">Discovery Provider (Hybrid)</h2>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-700">Provider</label>
                <select
                  value={form.search_provider || "duckduckgo"}
                  onChange={(e) => setForm({ ...form, search_provider: e.target.value })}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                >
                  <option value="duckduckgo">DuckDuckGo (Zero API Key)</option>
                  <option value="serper">Serper.dev (Google Search API)</option>
                  <option value="tavily">Tavily Search API</option>
                </select>
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-700">Optional Search API Key</label>
                <input
                  type="password"
                  value={form.search_api_key || ""}
                  onChange={(e) => setForm({ ...form, search_api_key: e.target.value })}
                  placeholder="Leave blank for Zero-API"
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-xs"
                />
              </div>
            </div>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-5 space-y-3">
            <div className="flex items-center gap-2">
              <Shield className="h-5 w-5 text-amber-600" />
              <h2 className="text-base font-bold text-slate-900">Anti-Spam Guardrails</h2>
            </div>
            <div className="grid grid-cols-3 gap-3">
              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-700">Daily Email Cap</label>
                <input
                  type="number"
                  value={form.daily_email_limit ?? 20}
                  onChange={(e) => setForm({ ...form, daily_email_limit: Number(e.target.value) })}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-xs"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-700">Max Follow-Ups</label>
                <input
                  type="number"
                  value={form.max_followups ?? 2}
                  onChange={(e) => setForm({ ...form, max_followups: Number(e.target.value) })}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-xs"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-700">Delay (Hours)</label>
                <input
                  type="number"
                  value={form.followup_delay_hours ?? 48}
                  onChange={(e) => setForm({ ...form, followup_delay_hours: Number(e.target.value) })}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-xs"
                />
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
