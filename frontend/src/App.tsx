import React, { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Compass, LayoutDashboard, MessageSquare, MonitorPlay, Settings, Ship, Table2 } from "lucide-react";
import { api } from "./api/client";
import { ForwarderDrawer } from "./components/ForwarderDrawer";
import { TopControlBar } from "./components/TopControlBar";
import { ComparisonPage } from "./pages/ComparisonPage";
import { ConversationsPage } from "./pages/ConversationsPage";
import { DashboardPage } from "./pages/DashboardPage";
import { DiscoveryPage } from "./pages/DiscoveryPage";
import { LiveBrowserPage } from "./pages/LiveBrowserPage";
import { SettingsPage } from "./pages/SettingsPage";

const NAV_ITEMS = [
  { id: "dashboard", code: "01", label: "Command Center", icon: LayoutDashboard },
  { id: "discovery", code: "02", label: "Discovery & Import", icon: Compass },
  { id: "live-browser", code: "03", label: "Live Browser Deck", icon: MonitorPlay },
  { id: "comparison", code: "04", label: "Comparison Matrix", icon: Table2 },
  { id: "conversations", code: "05", label: "Bilingual Inbox", icon: MessageSquare },
  { id: "settings", code: "06", label: "Settings & Route", icon: Settings },
];

export function App() {
  const [tab, setTab] = useState("dashboard");
  const [drawerForwarderId, setDrawerForwarderId] = useState<number | null>(null);

  const { data: stats } = useQuery({
    queryKey: ["stats"],
    queryFn: api.getStats,
    refetchInterval: 15000,
  });

  return (
    <div className="flex min-h-[100dvh] bg-paper text-hull">
      {/* Sidebar — Hull Charcoal Waybill Rail */}
      <aside className="hidden w-60 shrink-0 flex-col border-r border-hull bg-hull text-[#D5D9DE] md:flex">
        <div className="border-b border-white/10 px-5 py-5">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-sm border border-harbor-border/30 bg-harbor text-white">
              <Ship className="h-4 w-4" strokeWidth={1.75} />
            </div>
            <div>
              <div className="text-sm font-semibold tracking-tight text-white">FreightAgent PH</div>
              <div className="font-mono text-[10px] tracking-wider text-[#8E96A0]">
                CN → MNL · BAESA 1106
              </div>
            </div>
          </div>
          <div className="mt-3 flex items-center justify-between border-t border-white/10 pt-2.5 font-mono text-[10px] text-[#8E96A0]">
            <span>CORRIDOR</span>
            <span className="text-[#C8D3D3]">DDP LCL · AIR</span>
          </div>
        </div>

        <nav className="flex-1 space-y-0.5 p-3" aria-label="Primary navigation">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = tab === item.id;
            return (
              <button
                key={item.id}
                onClick={() => setTab(item.id)}
                className={`group relative flex min-h-[40px] w-full items-center justify-between rounded-sm px-3 py-2 text-left text-xs font-medium transition-[transform,background-color,color] duration-150 active:scale-[0.98] ${
                  active
                    ? "bg-white/[0.08] text-white"
                    : "text-[#A7B0B9] hover:bg-white/[0.04] hover:text-white"
                }`}
              >
                {active && (
                  <span
                    className="absolute inset-y-1.5 left-0 w-[2px] rounded-r bg-[#3AA8A8]"
                    aria-hidden="true"
                  />
                )}
                <span className="flex items-center gap-2.5">
                  <Icon
                    className={`h-4 w-4 ${active ? "text-[#5FC4C4]" : "text-[#7F8892] group-hover:text-[#B9C1C9]"}`}
                    strokeWidth={1.75}
                  />
                  <span>{item.label}</span>
                </span>
                <span className="font-mono text-[10px] text-[#6D757E]">{item.code}</span>
              </button>
            );
          })}
        </nav>

        <div className="border-t border-white/10 px-5 py-4 font-mono text-[10px] text-[#8E96A0]">
          <div className="flex items-center justify-between text-[#D5D9DE]">
            <span>ENGINE</span>
            <span>QWEN 3.8 FLASH</span>
          </div>
          <div className="mt-1 flex items-center justify-between">
            <span>BROWSERS</span>
            <span>FB :9222 · ALI :9223</span>
          </div>
        </div>
      </aside>

      {/* Main Content */}
      <div className="flex min-w-0 flex-1 flex-col">
        <TopControlBar stats={stats} />

        {/* Mobile Nav (< 768px) — min 44px tap targets */}
        <nav
          aria-label="Mobile navigation"
          className="flex gap-1.5 overflow-x-auto border-b border-rule bg-ledger px-4 py-2 md:hidden"
        >
          {NAV_ITEMS.map((item) => (
            <button
              key={item.id}
              onClick={() => setTab(item.id)}
              className={`min-h-[44px] shrink-0 rounded-sm border px-3 text-xs font-semibold transition active:scale-[0.98] ${
                tab === item.id
                  ? "border-harbor bg-harbor text-white"
                  : "border-rule bg-paper text-ink-muted"
              }`}
            >
              <span className="mr-1.5 font-mono text-[10px] opacity-75">{item.code}</span>
              {item.label}
            </button>
          ))}
        </nav>

        <main className="mx-auto w-full max-w-[1400px] flex-1 px-4 py-5 sm:px-6 sm:py-6">
          {tab === "dashboard" && (
            <DashboardPage
              onNavigate={setTab}
              onSelectForwarder={(id) => setDrawerForwarderId(id)}
            />
          )}
          {tab === "discovery" && <DiscoveryPage />}
          {tab === "live-browser" && <LiveBrowserPage />}
          {tab === "comparison" && (
            <ComparisonPage onSelectForwarder={(id) => setDrawerForwarderId(id)} />
          )}
          {tab === "conversations" && <ConversationsPage />}
          {tab === "settings" && <SettingsPage />}
        </main>
      </div>

      {drawerForwarderId !== null && (
        <ForwarderDrawer
          forwarderId={drawerForwarderId}
          onClose={() => setDrawerForwarderId(null)}
        />
      )}
    </div>
  );
}

export default App;
