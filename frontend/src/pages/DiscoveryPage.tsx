import React, { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Compass, FileUp, Loader2, Plus, Search } from "lucide-react";
import { api } from "../api/client";

export const DiscoveryPage: React.FC = () => {
  const qc = useQueryClient();
  const { data: defaultQueries = [] } = useQuery({
    queryKey: ["default-queries"],
    queryFn: api.getDefaultQueries,
  });
  const { data: jobs = [] } = useQuery({
    queryKey: ["discovery-jobs"],
    queryFn: api.getDiscoveryJobs,
  });

  const [queriesText, setQueriesText] = useState("");
  const [maxResults, setMaxResults] = useState(10);
  const [autoQueue, setAutoQueue] = useState(false);
  const [discoveryMode, setDiscoveryMode] = useState<"both" | "maps" | "web" | "priority_only">("priority_only");
  const [includeFacebook, setIncludeFacebook] = useState(true);
  const [includeFbGroups, setIncludeFbGroups] = useState(true);
  const [includeAlibaba, setIncludeAlibaba] = useState(true);
  const [enrichContacts, setEnrichContacts] = useState(true);
  const [notice, setNotice] = useState<string | null>(null);

  // Manual add form
  const [company, setCompany] = useState("");
  const [website, setWebsite] = useState("");
  const [email, setEmail] = useState("");
  const [whatsapp, setWhatsapp] = useState("");
  const [wechat, setWechat] = useState("");
  const [telegram, setTelegram] = useState("");
  const [notes, setNotes] = useState("");

  useEffect(() => {
    if (defaultQueries.length > 0 && !queriesText) {
      setQueriesText(defaultQueries.join("\n"));
    }
  }, [defaultQueries, queriesText]);

  const runSearchMut = useMutation({
    mutationFn: () =>
      api.runDiscovery({
        queries: queriesText
          .split("\n")
          .map((q) => q.trim())
          .filter(Boolean),
        max_results_per_query: maxResults,
        auto_queue_outreach: autoQueue,
        discovery_mode: discoveryMode,
        include_facebook: includeFacebook,
        include_fb_groups: includeFbGroups,
        include_alibaba: includeAlibaba,
        enrich_contacts: enrichContacts,
      }),
    onSuccess: (job) => {
      qc.invalidateQueries({ queryKey: ["discovery-jobs"] });
      qc.invalidateQueries({ queryKey: ["forwarders"] });
      qc.invalidateQueries({ queryKey: ["stats"] });
      setNotice(`Discovery finished via ${job.provider}: found ${job.leads_found} forwarders (${job.emails_found} with email).`);
    },
    onError: (e: Error) => setNotice(`Discovery error: ${e.message}`),
  });

  const manualMut = useMutation({
    mutationFn: () =>
      api.createForwarder({
        company_name: company,
        website_url: website || undefined,
        primary_email: email || undefined,
        whatsapp_number: whatsapp || undefined,
        wechat_id: wechat || undefined,
        telegram_handle: telegram || undefined,
        notes: notes || undefined,
        queue_outreach: autoQueue,
      }),
    onSuccess: (f) => {
      qc.invalidateQueries({ queryKey: ["forwarders"] });
      qc.invalidateQueries({ queryKey: ["stats"] });
      setCompany("");
      setWebsite("");
      setEmail("");
      setWhatsapp("");
      setWechat("");
      setTelegram("");
      setNotes("");
      setNotice(`Added "${f.company_name}" (${f.state}).`);
    },
    onError: (e: Error) => setNotice(`Error: ${e.message}`),
  });

  const importMut = useMutation({
    mutationFn: (file: File) => api.importLeadsFile(file, autoQueue),
    onSuccess: (res) => {
      qc.invalidateQueries({ queryKey: ["forwarders"] });
      qc.invalidateQueries({ queryKey: ["stats"] });
      setNotice(`Imported ${res.imported} forwarders (${res.skipped} skipped/duplicates).`);
    },
    onError: (e: Error) => setNotice(`Import error: ${e.message}`),
  });

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-slate-900">Forwarder Discovery & Import</h1>
        <p className="mt-0.5 text-sm text-slate-500">
          Zero-API DuckDuckGo + Playwright contact crawler (or optional Serper/Tavily API in Settings), plus CSV & manual entry
        </p>
      </div>

      {notice && (
        <div className="rounded-xl border border-indigo-200 bg-indigo-50 px-4 py-3 text-xs font-medium text-indigo-900">
          {notice}
        </div>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        {/* Automated Web Discovery */}
        <div className="rounded-xl border border-slate-200 bg-white p-5 space-y-4">
          <div className="flex items-center gap-2">
            <Compass className="h-5 w-5 text-indigo-600" />
            <h2 className="text-base font-bold text-slate-900">Automated Web Discovery</h2>
          </div>
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">
              Search Queries (one per line — English & Chinese supported)
            </label>
            <textarea
              rows={5}
              value={queriesText}
              onChange={(e) => setQueriesText(e.target.value)}
              className="w-full rounded-lg border border-slate-300 p-3 font-mono text-xs focus:border-indigo-500 focus:outline-none"
            />
          </div>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-700">
                Serper Discovery Mode
              </label>
              <select
                value={discoveryMode}
                onChange={(e) => setDiscoveryMode(e.target.value as "both" | "maps" | "web" | "priority_only")}
                className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700"
              >
                <option value="priority_only">Facebook + Alibaba Priority Only (Google Optional)</option>
                <option value="both">Priority + Google Maps & Web Search (All Sources)</option>
                <option value="maps">Google Maps / Places Only (Verified Businesses)</option>
                <option value="web">Google Web Search Only</option>
              </select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-700">
                Max results / query
              </label>
              <input
                type="number"
                min={1}
                max={100}
                value={maxResults}
                onChange={(e) => setMaxResults(Number(e.target.value))}
                className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
              />
            </div>
          </div>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            <label className="flex items-center gap-2 text-xs text-slate-700">
              <input
                type="checkbox"
                checked={includeFacebook}
                onChange={(e) => setIncludeFacebook(e.target.checked)}
                className="rounded border-slate-300 text-indigo-600"
              />
              Priority: Facebook Pages (<code className="font-mono">site:facebook.com</code>)
            </label>
            <label className="flex items-center gap-2 text-xs text-slate-700">
              <input
                type="checkbox"
                checked={includeFbGroups}
                onChange={(e) => setIncludeFbGroups(e.target.checked)}
                className="rounded border-slate-300 text-indigo-600"
              />
              Priority: Public FB Groups (<code className="font-mono">facebook.com/groups</code>)
            </label>
            <label className="flex items-center gap-2 text-xs text-slate-700">
              <input
                type="checkbox"
                checked={includeAlibaba}
                onChange={(e) => setIncludeAlibaba(e.target.checked)}
                className="rounded border-slate-300 text-indigo-600"
              />
              Priority: Alibaba (<code className="font-mono">site:alibaba.com</code>, no CAPTCHA)
            </label>
            <label className="flex items-center gap-2 text-xs text-slate-700">
              <input
                type="checkbox"
                checked={enrichContacts}
                onChange={(e) => setEnrichContacts(e.target.checked)}
                className="rounded border-slate-300 text-indigo-600"
              />
              Auto-enrich WhatsApp / Email for FB & Alibaba leads
            </label>
            <label className="flex items-center gap-2 text-xs text-slate-700 sm:col-span-2">
              <input
                type="checkbox"
                checked={autoQueue}
                onChange={(e) => setAutoQueue(e.target.checked)}
                className="rounded border-slate-300 text-indigo-600"
              />
              Auto-queue leads with email for autonomous outreach
            </label>
          </div>
          <button
            onClick={() => runSearchMut.mutate()}
            disabled={runSearchMut.isPending}
            className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-indigo-600 px-4 py-2.5 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
          >
            {runSearchMut.isPending ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" /> Searching & Crawling Contacts...
              </>
            ) : (
              <>
                <Search className="h-4 w-4" /> Run Automated Discovery
              </>
            )}
          </button>

          {/* CSV / Excel Import */}
          <div className="border-t border-slate-200 pt-4">
            <div className="mb-2 text-xs font-bold text-slate-800">Bulk Import from CSV or Excel (.xlsx)</div>
            <p className="mb-2 text-[11px] text-slate-500">
              Columns supported: <code className="font-mono">company_name, email, website, whatsapp, wechat, telegram, notes</code>
            </p>
            <label className="flex cursor-pointer items-center justify-center gap-2 rounded-lg border-2 border-dashed border-slate-300 bg-slate-50 px-4 py-4 text-xs font-semibold text-slate-700 hover:bg-slate-100">
              <FileUp className="h-4 w-4 text-indigo-600" />
              {importMut.isPending ? "Importing..." : "Click to upload .csv or .xlsx lead list"}
              <input
                type="file"
                accept=".csv,.xlsx"
                className="hidden"
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) importMut.mutate(f);
                }}
              />
            </label>
          </div>
        </div>

        {/* Manual Forwarder Add */}
        <div className="rounded-xl border border-slate-200 bg-white p-5 space-y-3">
          <div className="flex items-center gap-2">
            <Plus className="h-5 w-5 text-emerald-600" />
            <h2 className="text-base font-bold text-slate-900">Add Forwarder Manually</h2>
          </div>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="sm:col-span-2">
              <label className="mb-1 block text-xs font-semibold text-slate-700">Company Name *</label>
              <input
                value={company}
                onChange={(e) => setCompany(e.target.value)}
                placeholder="e.g. Guangzhou Dragon PH Logistics"
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-700">Email (for Auto Outreach)</label>
              <input
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="sales@forwarder.com"
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-700">Website URL</label>
              <input
                value={website}
                onChange={(e) => setWebsite(e.target.value)}
                placeholder="https://forwarder.com"
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-700">WhatsApp Number</label>
              <input
                value={whatsapp}
                onChange={(e) => setWhatsapp(e.target.value)}
                placeholder="+8613800138000"
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-700">WeChat ID</label>
              <input
                value={wechat}
                onChange={(e) => setWechat(e.target.value)}
                placeholder="wx_gzlogistics"
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-700">Telegram Handle</label>
              <input
                value={telegram}
                onChange={(e) => setTelegram(e.target.value)}
                placeholder="@gz_ph_cargo"
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-700">Notes</label>
              <input
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="Referred by supplier / FB group"
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
              />
            </div>
          </div>
          <button
            onClick={() => manualMut.mutate()}
            disabled={!company.trim() || manualMut.isPending}
            className="mt-2 inline-flex w-full items-center justify-center gap-1.5 rounded-lg bg-slate-900 px-4 py-2.5 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-50"
          >
            <Plus className="h-4 w-4" /> Save Forwarder Lead
          </button>
        </div>
      </div>

      {/* Discovery Job History */}
      <div className="rounded-xl border border-slate-200 bg-white p-5">
        <h2 className="mb-3 text-sm font-bold text-slate-900">Recent Discovery Runs</h2>
        {jobs.length === 0 ? (
          <p className="text-xs text-slate-500">No discovery runs yet.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-200 text-[11px] uppercase text-slate-500">
                <tr>
                  <th className="py-2 pr-4">Date</th>
                  <th className="py-2 pr-4">Provider</th>
                  <th className="py-2 pr-4">Status</th>
                  <th className="py-2 pr-4">Leads Found</th>
                  <th className="py-2 pr-4">Emails Found</th>
                  <th className="py-2">Queries</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {jobs.map((j) => (
                  <tr key={j.id}>
                    <td className="py-2.5 pr-4 font-mono text-slate-600">{new Date(j.created_at).toLocaleString()}</td>
                    <td className="py-2.5 pr-4 font-semibold uppercase text-slate-700">{j.provider}</td>
                    <td className="py-2.5 pr-4">{j.status}</td>
                    <td className="py-2.5 pr-4 font-mono font-bold">{j.leads_found}</td>
                    <td className="py-2.5 pr-4 font-mono text-emerald-700">{j.emails_found}</td>
                    <td className="py-2.5 text-slate-500">{j.queries.join(" · ")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
};
