"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { Globe, LogOut, Menu, X } from "lucide-react";
import {
  CLIENT_CHANGED_EVENT,
  getSelectedClientId,
  logout,
  me,
  setSelectedClientId,
  websites,
  type ClientSummary,
  type Me,
} from "../../lib/api";
import { OpsNavList } from "./OpsSidebar";
import ActivityDrawer from "../../components/ActivityDrawer";
import CommandPalette from "../../components/CommandPalette";

/**
 * Site-wide website switcher + session status bar for the Agency Ops Console.
 * Also renders a responsive slide-over drawer for mobile viewports.
 */
export default function OpsHeader() {
  const [list, setList] = useState<ClientSummary[]>([]);
  const [selected, setSelected] = useState<string>("");
  const [user, setUser] = useState<Me | null>(null);
  const [mobileOpen, setMobileOpen] = useState(false);

  useEffect(() => {
    async function load() {
      try {
        const data = await websites.list(true);
        setList(data);
        const stored = getSelectedClientId();
        const resolved = data.find((c) => c.id === stored)?.id ?? data[0]?.id ?? "";
        setSelected(resolved);
        if (resolved && resolved !== stored) setSelectedClientId(resolved);
      } catch {
        setList([]);
      }
    }
    void load();
    window.addEventListener(CLIENT_CHANGED_EVENT, load);
    return () => window.removeEventListener(CLIENT_CHANGED_EVENT, load);
  }, []);

  useEffect(() => {
    (async () => {
      try {
        setUser(await me());
      } catch {
        setUser(null);
      }
    })();
  }, []);

  function onChange(value: string) {
    setSelected(value);
    setSelectedClientId(value);
  }

  const current = list.find((c) => c.id === selected);

  return (
    <>
      <header className="h-16 bg-white/95 backdrop-blur border-b border-slate-200 flex items-center gap-3 px-4 sm:px-8 sticky top-0 z-30">
        <button
          type="button"
          onClick={() => setMobileOpen(true)}
          aria-label="Open navigation menu"
          className="md:hidden p-2 -ml-1 rounded-lg text-slate-600 hover:bg-slate-100 hover:text-slate-900 transition"
        >
          <Menu className="w-5 h-5" />
        </button>

        <Globe className="w-4 h-4 text-slate-400 shrink-0 hidden sm:block" />
        <label htmlFor="website-switcher" className="text-xs font-medium uppercase tracking-wider text-slate-400 whitespace-nowrap hidden sm:inline">
          Website
        </label>
        <select
          id="website-switcher"
          value={selected}
          onChange={(e) => onChange(e.target.value)}
          disabled={list.length === 0}
          className="px-3 py-1.5 border border-slate-200 rounded-lg text-sm font-medium text-slate-800 bg-slate-50/70 hover:bg-white focus:outline-none focus:ring-2 focus:ring-sky-600 disabled:opacity-60 max-w-[190px] sm:max-w-xs truncate"
        >
          {list.length === 0 && <option value="">No websites yet</option>}
          {list.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name} ({c.primary_domain}){c.is_demo ? " — demo" : ""}
            </option>
          ))}
        </select>

        {current?.is_demo && (
          <span className="px-2 py-0.5 bg-violet-50 text-violet-700 border border-violet-200 rounded-full text-[11px] font-medium whitespace-nowrap hidden sm:inline-flex">
            Demo data
          </span>
        )}
        {current && (
          <span className="text-xs text-slate-400 hidden lg:inline whitespace-nowrap">
            {current.setup_progress}/{current.setup_total} setup complete
          </span>
        )}

        <div className="ml-auto flex items-center gap-2 sm:gap-3">
          <CommandPalette />
          <ActivityDrawer clientId={selected || null} clientName={current?.name} />
          {user && (
            <div className="hidden sm:flex items-center gap-2 text-xs">
              <span className="text-slate-600 font-medium">{user.email}</span>
              {user.role && (
                <span className="px-2 py-0.5 rounded-full bg-slate-100 text-slate-600 border border-slate-200 uppercase tracking-wider text-[10px] font-semibold">
                  {user.role}
                </span>
              )}
            </div>
          )}
          <button
            type="button"
            onClick={() => logout("/login")}
            aria-label="Sign out"
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-slate-200 text-xs font-medium text-slate-600 hover:bg-slate-100 hover:text-slate-900 transition"
          >
            <LogOut className="w-3.5 h-3.5" />
            <span className="hidden sm:inline">Sign out</span>
          </button>
        </div>
      </header>

      {/* Mobile slide-over navigation drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 md:hidden flex">
          <button
            type="button"
            aria-label="Close navigation overlay"
            onClick={() => setMobileOpen(false)}
            className="fixed inset-0 bg-slate-950/60 backdrop-blur-xs"
          />
          <aside className="relative z-10 w-72 max-w-[85vw] bg-slate-950 text-slate-100 flex flex-col shadow-2xl border-r border-slate-800">
            <div className="h-16 flex items-center justify-between px-5 border-b border-slate-800">
              <Link
                href="/"
                onClick={() => setMobileOpen(false)}
                className="flex items-center gap-2.5 font-bold text-base text-white"
              >
                <span className="w-7 h-7 rounded-lg bg-slate-900 border border-sky-500/40 flex items-center justify-center text-sky-400 font-black text-xs">
                  F
                </span>
                <span>Footnote Ops</span>
              </Link>
              <button
                type="button"
                onClick={() => setMobileOpen(false)}
                aria-label="Close navigation menu"
                className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800"
              >
                <X className="w-5 h-5" />
              </button>
            </div>
            <OpsNavList onNavigate={() => setMobileOpen(false)} />
          </aside>
        </div>
      )}
    </>
  );
}
