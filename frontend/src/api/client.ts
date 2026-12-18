export interface Campaign {
  id: number;
  name: string;
  is_active: boolean;
  product_name: string;
  product_specs: string;
  china_origin_notes: string;
  preferred_china_hubs: string;
  ph_destination_name: string;
  ph_destination_address: string;
  shipping_modes: string;
  terms_ddp: boolean;
  terms_cod: boolean;
  created_at: string;
  updated_at: string;
}

export interface Quote {
  id: number;
  forwarder_id: number;
  lcl_rate_per_cbm?: string | null;
  lcl_currency?: string | null;
  lcl_min_cbm?: string | null;
  lcl_pro_rata_status: string;
  lcl_pro_rata_notes?: string | null;
  air_rate_per_kg?: string | null;
  air_currency?: string | null;
  air_volumetric_divisor?: string | null;
  air_notes?: string | null;
  fcl_20ft_rate?: string | null;
  fcl_40ft_rate?: string | null;
  fcl_40hq_rate?: string | null;
  fcl_demurrage_free_days?: string | null;
  fcl_notes?: string | null;
  containers_per_week?: string | null;
  lcl_transit_days?: string | null;
  air_transit_days?: string | null;
  free_inspection_status: string;
  free_inspection_notes?: string | null;
  fragile_tape_status: string;
  fragile_tape_notes?: string | null;
  ddp_to_hc_status: string;
  ddp_notes?: string | null;
  cod_delivery_first_status: string;
  cod_notes?: string | null;
  china_warehouse_address?: string | null;
  china_contact_person?: string | null;
  china_contact_number?: string | null;
  ph_warehouse_address?: string | null;
  ph_contact_person?: string | null;
  ph_contact_number?: string | null;
  compliance_score: number;
  flags: Record<string, string>;
  missing_stage1_fields: string[];
  missing_stage2_fields: string[];
  ai_summary_en?: string | null;
  updated_at?: string | null;
}

export interface MessageItem {
  id: number;
  forwarder_id: number;
  channel: string;
  direction: "outbound" | "inbound";
  subject?: string | null;
  body_original: string;
  body_english?: string | null;
  detected_language?: string | null;
  attachments: { filename: string; path: string; size_bytes?: number; preview?: string }[];
  status: string;
  error_message?: string | null;
  created_at: string;
}

export interface Forwarder {
  id: number;
  campaign_id: number;
  company_name: string;
  website_url?: string | null;
  domain?: string | null;
  source: string;
  primary_email?: string | null;
  secondary_emails: string[];
  whatsapp_number?: string | null;
  viber_number?: string | null;
  wechat_id?: string | null;
  telegram_handle?: string | null;
  phone_numbers: string[];
  fb_page_id?: string | null;
  fb_thread_id?: string | null;
  fb_outreach_status?: string | null;
  fb_outreach_reason?: string | null;
  fb_outreach_checked_at?: string | null;
  service_modes?: string | null;
  wa_status?: string | null;
  wa_sent_number?: string | null;
  wa_last_checked_at?: string | null;
  platform?: string;
  detected_language: string;
  state: string;
  email_thread_subject?: string | null;
  follow_up_count: number;
  next_followup_at?: string | null;
  last_contacted_at?: string | null;
  last_reply_at?: string | null;
  telegram_notified: boolean;
  google_rating?: number | null;
  google_reviews_count?: number | null;
  maps_address?: string | null;
  notes?: string | null;
  created_at: string;
  updated_at: string;
  quote?: Quote | null;
  message_count: number;
  outbound_message_count?: number;
  outreach_badge?: "sent_1shot" | "workmate_existing" | "wa_viber_only" | "scraped_only" | "uncontacted" | string;
  messages?: MessageItem[];
}

export interface DiscoveryJob {
  id: number;
  campaign_id: number;
  provider: string;
  queries: string[];
  status: string;
  leads_found: number;
  emails_found: number;
  error_log?: string | null;
  created_at: string;
  completed_at?: string | null;
}

export interface AppSettings {
  llm_base_url: string;
  llm_api_key: string;
  llm_model: string;
  smtp_host: string;
  smtp_port: number;
  smtp_use_tls: boolean;
  imap_host: string;
  imap_port: number;
  email_address: string;
  email_password: string;
  sender_name: string;
  telegram_bot_token: string;
  telegram_chat_id: string;
  telegram_enabled: boolean;
  search_provider: string;
  search_api_key: string;
  automation_paused: boolean;
  fb_enabled?: boolean;
  alibaba_enabled?: boolean;
  one_shot_outreach_only?: boolean;
  inbox_watcher_enabled?: boolean;
  twocaptcha_api_key?: string;
  twocaptcha_enabled?: boolean;
  active_hours_start?: number;
  active_hours_end?: number;
  wa_outreach_enabled?: boolean;
  wa_daily_limit?: number;
  wa_min_delay_sec?: number;
  wa_max_delay_sec?: number;
  channel_mode?: "both" | "fb_only" | "alibaba_only" | "paused";
  dry_run_mode: boolean;
  daily_email_limit: number;
  max_followups: number;
  followup_delay_hours: number;
  imap_poll_minutes: number;
}

export interface WhatsAppStatus {
  wa_outreach_enabled: boolean;
  wa_daily_limit: number;
  sent_today: number;
  remaining_today: number;
  eligible_queue: number;
  sent_total: number;
  not_on_whatsapp_total: number;
  already_chatted_total: number;
  profile_exists: boolean;
  qr_connected_at?: string | null;
  last_error?: string | null;
  log_tail: string[];
}

export interface DashboardStats {
  total_forwarders: number;
  by_state: Record<string, number>;
  emails_sent_today: number;
  daily_email_limit: number;
  automation_paused: boolean;
  fb_enabled?: boolean;
  alibaba_enabled?: boolean;
  one_shot_outreach_only?: boolean;
  inbox_watcher_enabled?: boolean;
  active_hours_start?: number;
  active_hours_end?: number;
  channel_mode?: "both" | "fb_only" | "alibaba_only" | "paused";
  dry_run_mode: boolean;
  avg_compliance_score: number;
  complete_count: number;
  cod_accepted_count: number;
  active_campaign?: Campaign | null;
}

export interface HermesScheduleItem {
  name: string;
  label: string;
  channel: "facebook" | "alibaba" | "system";
  cadence: string;
  enabled: boolean;
  next_run_at?: string | null;
  next_display: string;
  mins_until?: number | null;
  last_display: string;
  last_status: string;
}

export interface LiveBrowserStatus {
  connected: boolean;
  cdp_port: number;
  tabs: { id: string; title: string; url: string }[];
  active_tab: { id: string; title: string; url: string } | null;
  error?: string;
}

export interface FbSubagentReport {
  run_id: string;
  mode?: string;
  dry_run?: boolean;
  groups_scanned?: { url?: string; name?: string; active?: boolean }[];
  forwarders_saved?: number;
  forwarders_with_email_or_wa?: number;
  messages_drafted_or_sent?: number;
  rate_cards_downloaded?: number;
  checkpoint_hit?: boolean;
  findings?: string[];
  errors?: string[];
  status?: string;
  received_at?: string;
}

export interface PipelineStatus {
  scraper_cdp_ok: boolean;
  alibaba_cdp_ok: boolean;
  fb_cdp_ok: boolean;
  alibaba_ready_to_chat_count: number;
  alibaba_ready_air_count: number;
  alibaba_ready_lcl_count: number;
  alibaba_unvetted_count: number;
  fb_ready_queue_count: number;
  buffer_min: number;
  buffer_max: number;
  needs_refill: boolean;
  needs_air_refill: boolean;
  scraper_owner: { job?: string; pid?: number; started_at?: number } | null;
  alibaba_chat_owner: { job?: string; pid?: number; started_at?: number } | null;
  fb_owner: { job?: string; pid?: number; started_at?: number } | null;
  scraper_pause_until: string | null;
}

export interface AssistedDraft {
  forwarder_id: number;
  stage: string;
  language: string;
  subject: string;
  message_text: string;
  whatsapp_url?: string | null;
  telegram_url?: string | null;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    ...init,
    headers: {
      ...(init?.body instanceof FormData ? {} : { "Content-Type": "application/json" }),
      ...(init?.headers || {}),
    },
  });
  if (!res.ok) {
    let msg = `HTTP ${res.status}`;
    try {
      const data = await res.json();
      if (Array.isArray(data.detail)) {
        msg = data.detail.map((d: { loc?: string[]; msg?: string }) => `${d.loc?.slice(-1)[0] || "field"}: ${d.msg || "invalid"}`).join("; ");
      } else if (typeof data.detail === "string") {
        msg = data.detail;
      } else if (typeof data.error === "string") {
        msg = data.error;
      }
    } catch {
      msg = (await res.text()) || msg;
    }
    throw new Error(msg);
  }
  return res.json();
}

export const api = {
  getStats: () => request<DashboardStats>("/api/dashboard/stats"),
  getSettings: () => request<AppSettings>("/api/settings"),
  updateSettings: (data: Partial<AppSettings>) =>
    request<AppSettings>("/api/settings", { method: "PATCH", body: JSON.stringify(data) }),
  testLlm: () => request<{ ok: boolean; model?: string; reply?: string; error?: string }>("/api/settings/test-llm", { method: "POST" }),
  testEmail: () => request<{ ok: boolean; smtp_ok?: boolean; imap_ok?: boolean; error?: string }>("/api/settings/test-email", { method: "POST" }),
  testTelegram: () => request<{ ok: boolean; error?: string }>("/api/settings/test-telegram", { method: "POST" }),
  testTwoCaptcha: () =>
    request<{ ok: boolean; balance?: number | null; error?: string | null }>("/api/settings/test-twocaptcha", { method: "POST" }),
  pauseScheduler: () => request<{ automation_paused: boolean; channel_mode?: string }>("/api/scheduler/pause", { method: "POST" }),
  resumeScheduler: () => request<{ automation_paused: boolean; channel_mode?: string }>("/api/scheduler/resume", { method: "POST" }),
  setChannelMode: (mode: "both" | "fb_only" | "alibaba_only" | "paused") =>
    request<{ automation_paused: boolean; fb_enabled: boolean; alibaba_enabled: boolean; channel_mode: string }>(
      "/api/scheduler/channel-mode",
      { method: "POST", body: JSON.stringify({ mode }) }
    ),
  pollNow: () => request<{ replies_processed: number; outreach_sent: number; followups_sent: number }>("/api/scheduler/poll-now", { method: "POST" }),

  getActiveCampaign: () => request<Campaign>("/api/campaigns/active"),
  updateCampaign: (id: number, data: Partial<Campaign>) =>
    request<Campaign>(`/api/campaigns/${id}`, { method: "PATCH", body: JSON.stringify(data) }),

  getDefaultQueries: () => request<string[]>("/api/discovery/default-queries"),
  getDiscoveryJobs: () => request<DiscoveryJob[]>("/api/discovery/jobs"),
  getLiveBrowserStatus: (cdpPort = 9222) =>
    request<LiveBrowserStatus>(`/api/discovery/live-browser/status?cdp_port=${cdpPort}`),
  getFbSubagentReports: () => request<FbSubagentReport[]>("/api/discovery/fb-subagent-reports"),
  getFbSubagentLive: () =>
    request<{ live_log: string[]; active_hermes_subagents: { profile: string; tail: string[] }[] }>(
      "/api/discovery/fb-subagent-live"
    ),
  getAlibabaLive: () => request<{ live_log: string[] }>("/api/discovery/alibaba-live"),
  getHermesSchedule: () => request<{ jobs: HermesScheduleItem[]; updated_at: string }>("/api/discovery/hermes-schedule"),
  getPipelineStatus: () => request<PipelineStatus>("/api/discovery/pipeline-status"),
  triggerPrevetter: (params?: { max_prep?: number; cdp_port?: number; live?: boolean }) =>
    request<{ started: boolean; max_prep: number; cdp_port: number; live: boolean }>(
      `/api/discovery/trigger-prevetter?max_prep=${params?.max_prep ?? 5}&cdp_port=${params?.cdp_port ?? 9224}&live=${params?.live ?? true}`,
      { method: "POST" }
    ),
  triggerAlibabaHarvester: (params?: { max_leads?: number; live?: boolean; cdp_port?: number }) =>
    request<{ started: boolean; max_leads: number; live: boolean }>(
      `/api/discovery/alibaba-harvester/run?max_leads=${params?.max_leads ?? 8}&live=${params?.live ?? false}&cdp_port=${params?.cdp_port ?? 9223}`,
      { method: "POST" }
    ),
  triggerAlibabaChatter: (params?: { max_dms?: number; live?: boolean; cdp_port?: number }) =>
    request<{ started: boolean; max_dms: number; live: boolean }>(
      `/api/discovery/alibaba-chatter/run?max_dms=${params?.max_dms ?? 3}&live=${params?.live ?? false}&cdp_port=${params?.cdp_port ?? 9223}`,
      { method: "POST" }
    ),
  triggerAlibabaWatcher: (params?: { max_replies?: number; live?: boolean; cdp_port?: number }) =>
    request<{ started: boolean; max_replies: number; live: boolean }>(
      `/api/discovery/alibaba-watcher/run?max_replies=${params?.max_replies ?? 10}&live=${params?.live ?? false}&cdp_port=${params?.cdp_port ?? 9223}`,
      { method: "POST" }
    ),
  triggerFbHarvester: (params?: { max_leads?: number; live?: boolean; cdp_port?: number }) =>
    request<{ started: boolean; max_leads: number }>(
      `/api/discovery/fb-harvester/run?max_leads=${params?.max_leads ?? 10}&live=${params?.live ?? false}&cdp_port=${params?.cdp_port ?? 9222}`,
      { method: "POST" }
    ),
  triggerFbChatter: (params?: { max_dms?: number; live?: boolean; cdp_port?: number }) =>
    request<{ started: boolean; max_dms: number; live: boolean }>(
      `/api/discovery/fb-chatter/run?max_dms=${params?.max_dms ?? 3}&live=${params?.live ?? false}&cdp_port=${params?.cdp_port ?? 9222}`,
      { method: "POST" }
    ),
  triggerFbWatcher: (params?: { max_replies?: number; live?: boolean; cdp_port?: number }) =>
    request<{ started: boolean; max_replies: number; live: boolean }>(
      `/api/discovery/fb-watcher/run?max_replies=${params?.max_replies ?? 5}&live=${params?.live ?? false}&cdp_port=${params?.cdp_port ?? 9222}`,
      { method: "POST" }
    ),
  runDiscovery: (payload: {
    queries: string[];
    max_results_per_query: number;
    auto_queue_outreach: boolean;
    discovery_mode?: "both" | "maps" | "web" | "priority_only";
    include_facebook?: boolean;
    include_fb_groups?: boolean;
    include_alibaba?: boolean;
    enrich_contacts?: boolean;
  }) =>
    request<DiscoveryJob>("/api/discovery/run", { method: "POST", body: JSON.stringify(payload) }),
  importLeadsFile: (file: File, autoQueue: boolean) => {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("auto_queue_outreach", String(autoQueue));
    return request<{ imported: number; skipped: number }>("/api/discovery/import", { method: "POST", body: fd });
  },

  syncWorkmateBlocklist: (channel: "both" | "fb" | "alibaba" = "both", live = true) =>
    request<{ started: boolean; channel: string; live: boolean }>(
      `/api/discovery/sync-workmate-blocklist?channel=${encodeURIComponent(channel)}&live=${live}`,
      { method: "POST" }
    ),
  getWhatsAppStatus: () => request<WhatsAppStatus>("/api/discovery/wa-status"),
  connectWhatsAppQR: () => request<{ started: boolean; mode: string }>("/api/discovery/wa-connect-qr", { method: "POST" }),
  runWhatsAppBatch: (max_sends = 5, live = true, visible = false) =>
    request<{ started: boolean; max_sends: number; live: boolean }>(
      `/api/discovery/wa-run-batch?max_sends=${max_sends}&live=${live}&visible=${visible}`,
      { method: "POST" }
    ),
  listForwarders: (params?: { state?: string; search?: string; sort_by?: string }) => {
    const q = new URLSearchParams();
    if (params?.state && params.state !== "ALL") q.set("state", params.state);
    if (params?.search) q.set("search", params.search);
    if (params?.sort_by) q.set("sort_by", params.sort_by);
    const qs = q.toString();
    return request<Forwarder[]>(`/api/forwarders${qs ? `?${qs}` : ""}`);
  },
  getForwarder: (id: number) => request<Forwarder>(`/api/forwarders/${id}`),
  createForwarder: (data: {
    company_name: string;
    website_url?: string;
    primary_email?: string;
    whatsapp_number?: string;
    viber_number?: string;
    wechat_id?: string;
    telegram_handle?: string;
    notes?: string;
    queue_outreach: boolean;
  }) => request<Forwarder>("/api/forwarders", { method: "POST", body: JSON.stringify(data) }),
  deleteForwarder: (id: number) => request<{ deleted: boolean }>(`/api/forwarders/${id}`, { method: "DELETE" }),
  updateForwarder: (
    id: number,
    data: {
      company_name?: string;
      website_url?: string;
      primary_email?: string;
      whatsapp_number?: string;
      viber_number?: string;
      wechat_id?: string;
      telegram_handle?: string;
      notes?: string;
    }
  ) => request<Forwarder>(`/api/forwarders/${id}`, { method: "PATCH", body: JSON.stringify(data) }),
  bulkQueueForwarders: (forwarder_ids?: number[]) =>
    request<{ queued: number }>("/api/forwarders/bulk-queue", {
      method: "POST",
      body: JSON.stringify({ forwarder_ids: forwarder_ids ?? null }),
    }),
  updateQuote: (id: number, data: Partial<Quote>) =>
    request<Quote>(`/api/forwarders/${id}/quote`, { method: "PATCH", body: JSON.stringify(data) }),
  triggerOutreach: (id: number) => request<MessageItem>(`/api/forwarders/${id}/trigger-outreach`, { method: "POST" }),
  requestWarehouse: (id: number) => request<MessageItem>(`/api/forwarders/${id}/request-warehouse`, { method: "POST" }),
  sendManualEmail: (id: number, payload: { subject?: string; body: string }) =>
    request<MessageItem>(`/api/forwarders/${id}/send-manual-email`, { method: "POST", body: JSON.stringify(payload) }),
  getAssistedDraft: (id: number) => request<AssistedDraft>(`/api/forwarders/${id}/assisted-draft`, { method: "POST" }),
  markAssistedSent: (id: number, channel: string, body: string) => {
    const fd = new FormData();
    fd.append("channel", channel);
    fd.append("body", body);
    return request<MessageItem>(`/api/forwarders/${id}/mark-assisted-sent`, { method: "POST", body: fd });
  },
  pasteReply: (id: number, payload: { channel: string; reply_text: string; auto_respond: boolean; file?: File | null }) => {
    const fd = new FormData();
    fd.append("channel", payload.channel);
    fd.append("reply_text", payload.reply_text);
    fd.append("auto_respond", String(payload.auto_respond));
    if (payload.file) fd.append("attachment", payload.file);
    return request<{
      forwarder_id: number;
      state: string;
      compliance_score: number;
      next_action: string;
    }>(`/api/forwarders/${id}/paste-reply`, { method: "POST", body: fd });
  },
};
