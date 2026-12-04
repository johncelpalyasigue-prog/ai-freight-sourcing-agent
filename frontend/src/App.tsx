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
  { id: "dashboard", label: "Command Center", icon: LayoutDashboard },
  { id: "discovery", label: "Discovery & Import", icon: Compass },
  { id: "live-browser", label: "Live Browser View", icon: MonitorPlay },
  { id: "comparison", label: "Comparison Matrix", icon: Table2 },
  { id: "conversations", label: "Bilingual Inbox", icon: MessageSquare },
  { id: "settings", label: "Settings & Campaign", icon: Settings },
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
    <div className="flex min-h-screen bg-slate-50">
      {/* Sidebar */}
      <aside className="hidden w-64 shrink-0 flex-col bg-slate-950 text-slate-200 md:flex">
        <div className="flex items-center gap-2.5 border-b border-slate-800 px-5 py-5">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-indigo-600 text-white">
            <Ship className="h-5 w-5" />
          </div>
          <div>
            <div className="text-sm font-bold tracking-tight text-white">FreightAgent PH</div>
            <div className="text-[11px] text-slate-400">China → Baesa QC (DDP)</div>
          </div>
        </div>

        <nav className="flex-1 space-y-1 p-3">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = tab === item.id;
            return (
              <button
                key={item.id}
                onClick={() => setTab(item.id)}
                className={`flex w-full items-center gap-3 rounded-lg px-3.5 py-2.5 text-left text-xs font-semibold transition ${
                  active
                    ? "bg-indigo-600 text-white shadow-xs"
                    : "text-slate-300 hover:bg-slate-900 hover:text-white"
                }`}
              >
                <Icon className="h-4 w-4" />
                {item.label}
              </button>
            );
          })}
        </nav>

        <div className="border-t border-slate-800 p-4 text-[11px] text-slate-400">
          <div className="font-semibold text-slate-300">Qwen 3.8 Flash Ready</div>
          <div className="mt-0.5">DDP LCL · Airfreight · Step 4 Auto</div>
        </div>
      </aside>

      {/* Main Content */}
      <div className="flex flex-1 flex-col min-w-0">
        <TopControlBar stats={stats} />

        {/* Mobile Nav */}
        <div className="flex gap-1 overflow-x-auto border-b border-slate-200 bg-white px-4 py-2 md:hidden">
          {NAV_ITEMS.map((item) => (
            <button
              key={item.id}
              onClick={() => setTab(item.id)}
              className={`shrink-0 rounded-lg px-3 py-1.5 text-xs font-semibold ${
                tab === item.id ? "bg-indigo-600 text-white" : "text-slate-600"
              }`}
            >
              {item.label}
            </button>
          ))}
        </div>

        <main className="mx-auto w-full max-w-7xl flex-1 p-6">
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
