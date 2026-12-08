"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { ArrowRight, Command, Compass, Search, Sparkles, X } from "lucide-react";

export interface PaletteEntry {
  id: string;
  group: "Pages & Sections" | "Actions";
  title: string;
  subtitle: string;
  href: string;
  kind?: "NAV" | "DO" | "DRAFT" | "MARK";
}

export const COMMAND_PALETTE_ENTRIES: PaletteEntry[] = [
  // Top-level Pages & Sections
  { id: "nav-today", group: "Pages & Sections", title: "Today", subtitle: "Active loop tracker, next best action, top issues & wins", href: "/ops", kind: "NAV" },
  { id: "nav-visibility", group: "Pages & Sections", title: "Visibility", subtitle: "Prompts, collection runs, citations, competitors & gaps", href: "/ops/visibility", kind: "NAV" },
  { id: "nav-visibility-prompts", group: "Pages & Sections", title: "Visibility → Prompts", subtitle: "Tracked buyer queries, research queue & CSV import", href: "/ops/visibility#prompts", kind: "NAV" },
  { id: "nav-visibility-runs", group: "Pages & Sections", title: "Visibility → Collection Runs", subtitle: "7-day engine health, failed runs & live triggers", href: "/ops/visibility#runs", kind: "NAV" },
  { id: "nav-visibility-citations", group: "Pages & Sections", title: "Visibility → Citations", subtitle: "Daily visibility trend & cited domain taxonomy", href: "/ops/visibility#citations", kind: "NAV" },
  { id: "nav-visibility-competitors", group: "Pages & Sections", title: "Visibility → Competitors", subtitle: "Brand vs. competitor matrix & gap prompts", href: "/ops/visibility#competitors", kind: "NAV" },
  { id: "nav-visibility-gaps", group: "Pages & Sections", title: "Visibility → Gaps & Slips", subtitle: "Detected slips & competitor citations with raw answer evidence", href: "/ops/visibility#gaps", kind: "NAV" },
  { id: "nav-fix", group: "Pages & Sections", title: "Fix", subtitle: "Prioritized issues queue, site crawl, robots/llms.txt & verification", href: "/ops/fix", kind: "NAV" },
  { id: "nav-fix-crawl", group: "Pages & Sections", title: "Fix → Site Crawl & Speed", subtitle: "AEO score & mobile PageSpeed telemetry", href: "/ops/fix#crawl", kind: "NAV" },
  { id: "nav-fix-edge", group: "Pages & Sections", title: "Fix → AI Crawlers & llms.txt", subtitle: "robots.txt AI bot rules, Edge hits & /llms.txt preview", href: "/ops/fix#edge", kind: "NAV" },
  { id: "nav-content", group: "Pages & Sections", title: "Content", subtitle: "Pipeline, approvals, published decay, off-site & PR outreach", href: "/ops/content", kind: "NAV" },
  { id: "nav-content-approvals", group: "Pages & Sections", title: "Content → Approvals & Decay", subtitle: "Human signoff queue & content decay refresh proposals", href: "/ops/content#decay", kind: "NAV" },
  { id: "nav-content-offsite", group: "Pages & Sections", title: "Content → Off-Site Threads", subtitle: "Reddit / Quora / HN community reply drafting", href: "/ops/content#offsite", kind: "NAV" },
  { id: "nav-content-outreach", group: "Pages & Sections", title: "Content → PR Outreach", subtitle: "Digital PR domain discovery & pitch dispatching", href: "/ops/content#outreach", kind: "NAV" },
  { id: "nav-results", group: "Pages & Sections", title: "Results", subtitle: "KPI attribution, won-gap proof, Search referrals & Executive Memos", href: "/ops/results", kind: "NAV" },
  { id: "nav-results-won", group: "Pages & Sections", title: "Results → Won Gaps Proof", subtitle: "Verified closed gaps with collection citation proof", href: "/ops/results#won-gaps", kind: "NAV" },
  { id: "nav-results-search", group: "Pages & Sections", title: "Results → Search & AI Referrals", subtitle: "Search Console & GA4 telemetry (explicit live vs. synthetic status)", href: "/ops/results#search", kind: "NAV" },
  { id: "nav-results-memos", group: "Pages & Sections", title: "Results → Executive Memos", subtitle: "30-day client memos, approval gates & dossier exports", href: "/ops/results#memos", kind: "NAV" },
  { id: "nav-websites", group: "Pages & Sections", title: "Websites", subtitle: "Portfolio list & 7-step guided website setup stepper", href: "/ops/websites", kind: "NAV" },
  { id: "nav-settings", group: "Pages & Sections", title: "Settings", subtitle: "Users, safety caps, engine drift baselines, daemon & audit trail", href: "/ops/settings", kind: "NAV" },
  { id: "nav-portal", group: "Pages & Sections", title: "Preview as client", subtitle: "Open separate Client Portal view", href: "/portal", kind: "NAV" },
  { id: "nav-methodology", group: "Pages & Sections", title: "Methodology (?)", subtitle: "Formulas, answer attribution & verification documentation", href: "/methodology", kind: "NAV" },

  // Key Actions by verb + object name
  { id: "act-setup-site", group: "Actions", title: "Set up this website", subtitle: "Open guided setup stepper or auto-calibrate active website", href: "/ops/websites", kind: "DO" },
  { id: "act-run-collection", group: "Actions", title: "Run active prompts on AI engines", subtitle: "Jump to Collection Health & preview prompt run", href: "/ops/visibility#runs", kind: "DO" },
  { id: "act-run-audit", group: "Actions", title: "Run Live Site Audit", subtitle: "Crawl homepage, JSON-LD, robots.txt, sitemap & PageSpeed", href: "/ops/fix#crawl", kind: "DO" },
  { id: "act-verify-fix", group: "Actions", title: "Verify fixes & remediate issues", subtitle: "Run Fix now, generate dev briefs, or Verify single issues", href: "/ops/fix#issues", kind: "DO" },
  { id: "act-scan-decay", group: "Actions", title: "Scan published content for decay", subtitle: "Check citation drops & create refresh proposals", href: "/ops/content#decay", kind: "DO" },
  { id: "act-draft-memo", group: "Actions", title: "Generate 30-day Executive Memo", subtitle: "Draft monthly client report for human review", href: "/ops/results#memos", kind: "DRAFT" },
  { id: "act-sync-search", group: "Actions", title: "Sync Search & Referral Data", subtitle: "Refresh GSC/GA4 summary on Results", href: "/ops/results#search", kind: "DO" },
  { id: "act-safety-caps", group: "Actions", title: "Manage Client Safety Caps", subtitle: "Inspect and update prompt, run, and spend limits", href: "/ops/settings#caps", kind: "DO" },
  { id: "act-reparse", group: "Actions", title: "Re-parse historical answers & check drift", subtitle: "Re-run parser and re-baseline drifted model engines", href: "/ops/settings#engines", kind: "DO" },
];

export default function CommandPalette() {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setOpen((v) => !v);
      } else if (e.key === "Escape") {
        setOpen(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  useEffect(() => {
    if (open) {
      setTimeout(() => inputRef.current?.focus(), 10);
    }
  }, [open]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return COMMAND_PALETTE_ENTRIES;
    return COMMAND_PALETTE_ENTRIES.filter(
      (item) =>
        item.title.toLowerCase().includes(q) ||
        item.subtitle.toLowerCase().includes(q) ||
        item.group.toLowerCase().includes(q),
    );
  }, [query]);

  function navigateTo(href: string) {
    setOpen(false);
    setQuery("");
    router.push(href);
  }

  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        aria-label="Open command palette"
        className="inline-flex items-center gap-2 px-2.5 py-1.5 rounded-lg border border-slate-200 bg-slate-50/70 hover:bg-white text-xs text-slate-500 hover:text-slate-800 transition"
      >
        <Search className="w-3.5 h-3.5" />
        <span className="hidden lg:inline">Quick jump</span>
        <kbd className="hidden sm:inline-flex items-center gap-0.5 px-1.5 py-0.5 text-[10px] font-mono bg-white border border-slate-200 rounded text-slate-500">
          <Command className="w-2.5 h-2.5" />K
        </kbd>
      </button>

      {open && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Command palette"
          className="fixed inset-0 z-50 bg-slate-950/50 backdrop-blur-xs flex items-start justify-center pt-[12vh] p-4"
        >
          <div className="bg-white border border-slate-200 rounded-2xl w-full max-w-xl shadow-2xl overflow-hidden flex flex-col max-h-[70vh]">
            <div className="px-4 py-3 border-b border-slate-100 flex items-center gap-2.5">
              <Search className="w-4 h-4 text-slate-400 shrink-0" />
              <input
                ref={inputRef}
                type="text"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && filtered.length > 0) {
                    e.preventDefault();
                    navigateTo(filtered[0].href);
                  }
                }}
                placeholder="Jump to any page, section, or action…"
                className="flex-1 text-sm text-slate-900 placeholder:text-slate-400 focus:outline-none"
              />
              <button
                type="button"
                onClick={() => setOpen(false)}
                aria-label="Close command palette"
                className="p-1 rounded-lg text-slate-400 hover:text-slate-700"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="overflow-y-auto p-2 space-y-3">
              {filtered.length === 0 ? (
                <div className="py-8 text-center text-xs text-slate-400">
                  No pages or actions match &ldquo;{query}&rdquo;.
                </div>
              ) : (
                (["Pages & Sections", "Actions"] as const).map((group) => {
                  const rows = filtered.filter((item) => item.group === group);
                  if (rows.length === 0) return null;
                  return (
                    <div key={group} className="space-y-1">
                      <div className="px-3 pt-1 text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                        {group}
                      </div>
                      {rows.map((item) => (
                        <button
                          key={item.id}
                          type="button"
                          onClick={() => navigateTo(item.href)}
                          className="w-full px-3 py-2 rounded-xl flex items-center justify-between gap-3 text-left hover:bg-slate-100 transition group"
                        >
                          <div className="flex items-start gap-2.5 min-w-0">
                            {group === "Actions" ? (
                              <Sparkles className="w-4 h-4 text-sky-600 shrink-0 mt-0.5" />
                            ) : (
                              <Compass className="w-4 h-4 text-slate-400 shrink-0 mt-0.5" />
                            )}
                            <div className="min-w-0">
                              <div className="text-sm font-medium text-slate-900 truncate">{item.title}</div>
                              <div className="text-xs text-slate-500 truncate">{item.subtitle}</div>
                            </div>
                          </div>
                          <div className="flex items-center gap-2 shrink-0">
                            {item.kind && item.kind !== "NAV" && (
                              <span className="px-1.5 py-0.5 rounded border border-sky-200 bg-sky-50 text-sky-700 text-[10px] font-bold">
                                {item.kind}
                              </span>
                            )}
                            <ArrowRight className="w-3.5 h-3.5 text-slate-300 group-hover:text-slate-600" />
                          </div>
                        </button>
                      ))}
                    </div>
                  );
                })
              )}
            </div>
          </div>
        </div>
      )}
    </>
  );
}
