import React, { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Compass, FileUp, Loader2, Plus, Search } from "lucide-react";
import { api } from "../api/client";
import { WaybillStrip } from "../components/WaybillStrip";

export const DiscoveryPage: React.FC = () => {
  const qc = useQueryClient();
  const { data: defaultQueries = [] } = useQuery({
    queryKey: ["default-queries"],
    queryFn: api.getDefaultQueries,
  });
  const { data: jobs = [], isLoading: jobsLoading } = useQuery({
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
  const [notice, setNotice] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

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
      setNotice({
        kind: "ok",
        text: `Discovery finished via ${job.provider}: ${job.leads_found} forwarders found (${job.emails_found} with email).`,
      });
    },
    onError: (e: Error) => setNotice({ kind: "err", text: `Discovery error: ${e.message}` }),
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
      setNotice({ kind: "ok", text: `Added "${f.company_name}" (${f.state}).` });
    },
    onError: (e: Error) => setNotice({ kind: "err", text: `Error: ${e.message}` }),
  });

  const importMut = useMutation({
    mutationFn: (file: File) => api.importLeadsFile(file, autoQueue),
    onSuccess: (res) => {
      qc.invalidateQueries({ queryKey: ["forwarders"] });
      qc.invalidateQueries({ queryKey: ["stats"] });
      setNotice({ kind: "ok", text: `Imported ${res.imported} forwarders (${res.skipped} skipped/duplicates).` });
    },
    onError: (e: Error) => setNotice({ kind: "err", text: `Import error: ${e.message}` }),
  });

  return (
    <div className="space-y-6 manifest-reveal">
      <div className="border-b border-rule pb-4">
        <div className="manifest-kicker">02 · SOURCING & INGESTION</div>
        <h1 className="manifest-title mt-1">Forwarder Discovery & Import</h1>
        <p className="mt-1 max-w-[65ch] text-xs leading-relaxed text-ink-muted">
          Automated web & Playwright contact harvesting for Facebook, Alibaba, and Google, plus bulk CSV/Excel upload and manual entry.
        </p>
      </div>

      {notice && (
        <div
          className={`rounded-md border px-4 py-2.5 text-xs font-medium ${
            notice.kind === "err"
              ? "border-[#F5B8B4] bg-[#FEF2F2] text-[#B42318]"
              : "border-harbor-border bg-harbor-tint text-harbor"
          }`}
        >
          {notice.text}
        </div>
      )}

      {/* Asymmetric 7/5 Grid */}
      <section className="manifest-panel overflow-hidden">
        <WaybillStrip
          index="WB-02"
          origin="FB · ALIBABA · WEB"
          destination="LEAD MANIFEST"
          modeTag="AUTO + CSV"
        />

        <div className="grid grid-cols-1 divide-y divide-rule lg:grid-cols-12 lg:divide-x lg:divide-y-0">
          {/* Left 7 Cols: Automated Web Discovery + CSV Import */}
          <div className="space-y-4 p-5 lg:col-span-7">
            <div className="flex items-center gap-2 border-b border-rule pb-3">
              <Compass className="h-4 w-4 text-harbor" strokeWidth={1.75} />
              <h2 className="text-sm font-semibold text-hull">Automated Web Discovery</h2>
            </div>

            <div>
              <label htmlFor="disc-queries" className="manifest-label">
                Search Queries (one per line · English & Chinese)
              </label>
              <textarea
                id="disc-queries"
                rows={5}
                value={queriesText}
                onChange={(e) => setQueriesText(e.target.value)}
                className="manifest-input font-mono"
              />
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <div className="sm:col-span-2">
                <label htmlFor="disc-mode" className="manifest-label">
                  Discovery Mode
                </label>
                <select
                  id="disc-mode"
                  value={discoveryMode}
                  onChange={(e) => setDiscoveryMode(e.target.value as "both" | "maps" | "web" | "priority_only")}
                  className="manifest-input font-medium"
                >
                  <option value="priority_only">Facebook + Alibaba Priority Only</option>
                  <option value="both">Priority + Google Maps & Web Search</option>
                  <option value="maps">Google Maps / Places Only</option>
                  <option value="web">Google Web Search Only</option>
                </select>
              </div>
              <div>
                <label htmlFor="disc-max" className="manifest-label">
                  Max / Query
                </label>
                <input
                  id="disc-max"
                  type="number"
                  min={1}
                  max={100}
                  value={maxResults}
                  onChange={(e) => setMaxResults(Number(e.target.value))}
                  className="manifest-input font-mono"
                />
              </div>
            </div>

            <div className="grid grid-cols-1 gap-2 rounded-sm border border-rule bg-paper/60 p-3 sm:grid-cols-2">
              <label className="flex cursor-pointer items-center gap-2 text-xs text-hull">
                <input
                  type="checkbox"
                  checked={includeFacebook}
                  onChange={(e) => setIncludeFacebook(e.target.checked)}
                  className="h-3.5 w-3.5 rounded-sm border-rule accent-[#0F6B6B]"
                />
                Facebook Pages (<code className="font-mono text-[11px] text-ink-muted">facebook.com</code>)
              </label>
              <label className="flex cursor-pointer items-center gap-2 text-xs text-hull">
                <input
                  type="checkbox"
                  checked={includeFbGroups}
                  onChange={(e) => setIncludeFbGroups(e.target.checked)}
                  className="h-3.5 w-3.5 rounded-sm border-rule accent-[#0F6B6B]"
                />
                Public FB Groups
              </label>
              <label className="flex cursor-pointer items-center gap-2 text-xs text-hull">
                <input
                  type="checkbox"
                  checked={includeAlibaba}
                  onChange={(e) => setIncludeAlibaba(e.target.checked)}
                  className="h-3.5 w-3.5 rounded-sm border-rule accent-[#0F6B6B]"
                />
                Alibaba Storefronts
              </label>
              <label className="flex cursor-pointer items-center gap-2 text-xs text-hull">
                <input
                  type="checkbox"
                  checked={enrichContacts}
                  onChange={(e) => setEnrichContacts(e.target.checked)}
                  className="h-3.5 w-3.5 rounded-sm border-rule accent-[#0F6B6B]"
                />
                Auto-enrich WA / Email
              </label>
              <label className="flex cursor-pointer items-center gap-2 text-xs text-hull sm:col-span-2">
                <input
                  type="checkbox"
                  checked={autoQueue}
                  onChange={(e) => setAutoQueue(e.target.checked)}
                  className="h-3.5 w-3.5 rounded-sm border-rule accent-[#0F6B6B]"
                />
                Auto-queue leads with email for outreach
              </label>
            </div>

            <button
              onClick={() => runSearchMut.mutate()}
              disabled={runSearchMut.isPending}
              className="manifest-btn-primary w-full"
            >
              {runSearchMut.isPending ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" strokeWidth={1.75} /> Running Discovery Crawl...
                </>
              ) : (
                <>
                  <Search className="h-4 w-4" strokeWidth={1.75} /> Run Automated Discovery
                </>
              )}
            </button>

            <div className="border-t border-rule pt-4">
              <div className="manifest-kicker">BULK SHEET IMPORT</div>
              <p className="mt-1 text-[11px] text-ink-muted">
                Columns: <code className="font-mono text-hull">company_name, email, website, whatsapp, wechat, telegram, notes</code>
              </p>
              <label className="mt-2.5 flex cursor-pointer items-center justify-center gap-2 rounded-md border border-dashed border-[#C8C8C0] bg-paper px-4 py-3.5 text-xs font-semibold text-hull transition hover:border-harbor hover:bg-harbor-tint/40">
                <FileUp className="h-4 w-4 text-harbor" strokeWidth={1.75} />
                {importMut.isPending ? "Importing lead sheet..." : "Upload .csv or .xlsx lead list"}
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

          {/* Right 5 Cols: Manual Entry */}
          <div className="space-y-3.5 bg-paper/45 p-5 lg:col-span-5">
            <div className="flex items-center gap-2 border-b border-rule pb-3">
              <Plus className="h-4 w-4 text-harbor" strokeWidth={1.75} />
              <h2 className="text-sm font-semibold text-hull">Manual Lead Registration</h2>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div className="sm:col-span-2">
                <label htmlFor="man-company" className="manifest-label">
                  Company Name *
                </label>
                <input
                  id="man-company"
                  value={company}
                  onChange={(e) => setCompany(e.target.value)}
                  placeholder="e.g. Guangzhou Kute Supply Chain Co., Ltd."
                  className="manifest-input"
                />
              </div>
              <div>
                <label htmlFor="man-email" className="manifest-label">
                  Email
                </label>
                <input
                  id="man-email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="sales@forwarder.com"
                  className="manifest-input font-mono"
                />
              </div>
              <div>
                <label htmlFor="man-web" className="manifest-label">
                  Website / FB URL
                </label>
                <input
                  id="man-web"
                  value={website}
                  onChange={(e) => setWebsite(e.target.value)}
                  placeholder="https://facebook.com/..."
                  className="manifest-input font-mono"
                />
              </div>
              <div>
                <label htmlFor="man-wa" className="manifest-label">
                  WhatsApp
                </label>
                <input
                  id="man-wa"
                  value={whatsapp}
                  onChange={(e) => setWhatsapp(e.target.value)}
                  placeholder="+8613800138000"
                  className="manifest-input font-mono"
                />
              </div>
              <div>
                <label htmlFor="man-wx" className="manifest-label">
                  WeChat ID
                </label>
                <input
                  id="man-wx"
                  value={wechat}
                  onChange={(e) => setWechat(e.target.value)}
                  placeholder="wx_gzlogistics"
                  className="manifest-input font-mono"
                />
              </div>
              <div>
                <label htmlFor="man-tg" className="manifest-label">
                  Telegram Handle
                </label>
                <input
                  id="man-tg"
                  value={telegram}
                  onChange={(e) => setTelegram(e.target.value)}
                  placeholder="@gz_ph_cargo"
                  className="manifest-input font-mono"
                />
              </div>
              <div>
                <label htmlFor="man-notes" className="manifest-label">
                  Notes
                </label>
                <input
                  id="man-notes"
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  placeholder="Referred by supplier / FB post"
                  className="manifest-input"
                />
              </div>
            </div>

            <button
              onClick={() => manualMut.mutate()}
              disabled={!company.trim() || manualMut.isPending}
              className="manifest-btn-dark w-full"
            >
              <Plus className="h-4 w-4" strokeWidth={1.75} /> Save Forwarder Lead
            </button>
          </div>
        </div>
      </section>

      {/* Discovery Run History Ledger */}
      <section className="manifest-panel overflow-hidden">
        <div className="border-b border-rule px-5 py-3">
          <div className="manifest-kicker">CRAWL LOG</div>
          <h2 className="mt-0.5 text-sm font-semibold text-hull">Recent Discovery Runs</h2>
        </div>

        {jobsLoading ? (
          <div className="space-y-2.5 p-5">
            <div className="h-4 w-full animate-pulse rounded-sm bg-recessed" />
            <div className="h-4 w-3/4 animate-pulse rounded-sm bg-recessed" />
          </div>
        ) : jobs.length === 0 ? (
          <p className="p-5 text-xs text-ink-muted">
            No discovery runs recorded yet. Configure your search queries above and launch a run.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-rule bg-recessed/70 font-mono text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
                <tr>
                  <th className="px-5 py-2.5">Timestamp</th>
                  <th className="px-3 py-2.5">Provider</th>
                  <th className="px-3 py-2.5">Status</th>
                  <th className="px-3 py-2.5">Leads</th>
                  <th className="px-3 py-2.5">Emails</th>
                  <th className="px-5 py-2.5">Queries</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-rule">
                {jobs.map((j) => (
                  <tr key={j.id} className="hover:bg-paper">
                    <td className="px-5 py-2.5 font-mono text-[11px] text-ink-muted">
                      {new Date(j.created_at).toLocaleString()}
                    </td>
                    <td className="px-3 py-2.5 font-mono text-[11px] font-semibold uppercase text-hull">
                      {j.provider}
                    </td>
                    <td className="px-3 py-2.5 font-mono text-[11px] text-ink-muted">{j.status}</td>
                    <td className="px-3 py-2.5 font-mono font-semibold text-hull">{j.leads_found}</td>
                    <td className="px-3 py-2.5 font-mono font-semibold text-[#157347]">{j.emails_found}</td>
                    <td className="px-5 py-2.5 text-ink-muted">{j.queries.join(" · ")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
};
