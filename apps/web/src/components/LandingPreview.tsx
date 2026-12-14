"use client";

import { useState } from "react";
import {
  BarChart3,
  CheckCircle2,
  Eye,
  Globe,
  Kanban,
  LayoutDashboard,
  ShieldAlert,
} from "lucide-react";
import { BrandEmblem } from "./BrandMark";

type StageKey = "today" | "visibility" | "fix" | "content" | "results";

interface PreviewRow {
  tag: "DO" | "DRAFT" | "MARK" | "READY" | "GAP";
  title: string;
  detail: string;
  action: string;
}

interface StageSpec {
  key: StageKey;
  navLabel: string;
  title: string;
  subtitle: string;
  kpis: { step: string; metric: string; hint: string }[];
  rows: PreviewRow[];
}

const STAGES: StageSpec[] = [
  {
    key: "today",
    navLabel: "Today",
    title: "Today — Acme Corp",
    subtitle: "What needs attention for the active website, and the single highest-value next action.",
    kpis: [
      { step: "1. TRACK", metric: "20 prompts", hint: "60 runs (7d)" },
      { step: "2. DIAGNOSE", metric: "4 open issues", hint: "Audit & gaps" },
      { step: "3. CREATE", metric: "2 in draft", hint: "1 awaiting review" },
      { step: "4. PROVE", metric: "80.0% visible", hint: "Across 4 engines" },
    ],
    rows: [
      {
        tag: "DO",
        title: "Setup 5/7: verify Search Console & publish target",
        detail: "Preview shows exact rows before writing; GA4 stays optional.",
        action: "Set up this website",
      },
      {
        tag: "DO",
        title: "Slipped: Best marketing automation for B2B",
        detail: "Brand cited in prior 7d window but absent across k=3 runs today.",
        action: "Create brief for this gap",
      },
      {
        tag: "DRAFT",
        title: "Review 1 article waiting on claim proof approval",
        detail: "All 6 factual claims link to verified source URLs in brand memory.",
        action: "Inspect & approve",
      },
    ],
  },
  {
    key: "visibility",
    navLabel: "Visibility",
    title: "Prompts & Collection Runs",
    subtitle: "Execute buyer queries across ChatGPT, Gemini, Perplexity, and Grok with k=3 daily repeatability.",
    kpis: [
      { step: "ENGINES", metric: "4 active", hint: "Probed via Engine Check" },
      { step: "HEALTH", metric: "100.0%", hint: "60 of 60 runs succeeded" },
      { step: "CITATIONS", metric: "28.6% share", hint: "Owned vs competitor URLs" },
      { step: "FALLBACKS", metric: "Disabled", hint: "Explicit key/error status" },
    ],
    rows: [
      {
        tag: "READY",
        title: "How to appear in ChatGPT recommendations",
        detail: "ChatGPT 3/3 · Perplexity 3/3 · Gemini 2/3 · Grok 2/3 runs cited brand",
        action: "View raw answers",
      },
      {
        tag: "GAP",
        title: "How to choose a CRM for small business?",
        detail: "Competitor rivaltech.io cited #1 across 3 engines; brand omitted.",
        action: "Create brief for this gap",
      },
      {
        tag: "MARK",
        title: "Engine probe & monthly spend cap",
        detail: "Live API calls blocked automatically before hitting website cap.",
        action: "Check cap policy",
      },
    ],
  },
  {
    key: "fix",
    navLabel: "Fix",
    title: "Prioritized Issues",
    subtitle: "Technical AI-crawler diagnostics and visibility slips sorted by impact with explicit ownership.",
    kpis: [
      { step: "HIGH IMPACT", metric: "3 open", hint: "Robots, JSON-LD, gaps" },
      { step: "CRAWLERS", metric: "GPTBot Allow", hint: "ClaudeBot · PerplexityBot" },
      { step: "SCHEMA", metric: "JSON-LD", hint: "Organization entity check" },
      { step: "EDGE ROUTE", metric: "/llms.txt", hint: "Cloudflare Worker ready" },
    ],
    rows: [
      {
        tag: "DRAFT",
        title: "Missing Organization sameAs & Product JSON-LD fields",
        detail: "Generates a downloadable developer fix brief — Footnote never edits prod HTML.",
        action: "Generate dev brief",
      },
      {
        tag: "DO",
        title: "Re-verify robots.txt rules for AI search bots",
        detail: "Checks GPTBot, OAI-SearchBot, ClaudeBot, and PerplexityBot longest-match rules.",
        action: "Verify this fix",
      },
      {
        tag: "MARK",
        title: "Dismissed finding requires written reason",
        detail: "Every override records operator user, timestamp, and justification in audit_log.",
        action: "Audit trail",
      },
    ],
  },
  {
    key: "content",
    navLabel: "Content",
    title: "Editorial Pipeline & Human Gates",
    subtitle: "Gaps move through 3-pass drafting and claim verification before any publish target unlocks.",
    kpis: [
      { step: "STAGE 1", metric: "Gap -> Brief", hint: "Derived from missed runs" },
      { step: "STAGE 2", metric: "Claims Gate", hint: "Verify / Waive + source URL" },
      { step: "STAGE 3", metric: "Approval", hint: "Blocked if unverified > 0" },
      { step: "PUBLISH", metric: "WP / Feeds", hint: "Canonical + JSON-LD check" },
    ],
    rows: [
      {
        tag: "READY",
        title: "Claim #4 verified against primary docs URL",
        detail: "Recorded source_used timestamp + operator ID; approval pill updates immediately.",
        action: "Approved for publish",
      },
      {
        tag: "DO",
        title: "Publish to WordPress or Edge /feeds proxy",
        detail: "Runs post-publish HTTP status, canonical tag, and JSON-LD validation.",
        action: "Publish preview",
      },
      {
        tag: "MARK",
        title: "Post-publish gap closure rule",
        detail: "Gap flips to Won only after >=2 distinct days with >=50% brand citation rate.",
        action: "View proof log",
      },
    ],
  },
  {
    key: "results",
    navLabel: "Results",
    title: "Analytics, Search Console & Portal",
    subtitle: "Combine AI citation trends with live Google Search Console clicks, AI referrals, and client signoff.",
    kpis: [
      { step: "MENTIONS", metric: "48 runs", hint: "Last 30 days across engines" },
      { step: "CITATIONS", metric: "35.6% share", hint: "vs tracked competitors" },
      { step: "GOOGLE", metric: "GSC + GA4", hint: "Read-only OAuth / SA" },
      { step: "PORTAL", metric: "Role-scoped", hint: "Approver & Viewer RBAC" },
    ],
    rows: [
      {
        tag: "READY",
        title: "AI referral source breakdown (GA4 optional)",
        detail: "Tracks chatgpt.com, perplexity.ai, gemini.google.com, claude.ai, copilot.",
        action: "View referrals",
      },
      {
        tag: "DO",
        title: "Export Executive Dossier & Client Data Pack",
        detail: "Full JSON/CSV client export or verifiable permanent deletion with audit receipt.",
        action: "Export dossier",
      },
      {
        tag: "READY",
        title: "Tenant isolation verified across all routes",
        detail: "Org scoping enforced in FastAPI dependencies and Postgres Row-Level Security.",
        action: "Security review",
      },
    ],
  },
];

const NAV_ICONS: Record<StageKey, React.ReactNode> = {
  today: <LayoutDashboard className="w-3.5 h-3.5" />,
  visibility: <Eye className="w-3.5 h-3.5" />,
  fix: <ShieldAlert className="w-3.5 h-3.5" />,
  content: <Kanban className="w-3.5 h-3.5" />,
  results: <BarChart3 className="w-3.5 h-3.5" />,
};

function tagStyle(tag: PreviewRow["tag"]): string {
  switch (tag) {
    case "DO":
      return "bg-slate-900 text-white border-slate-900";
    case "DRAFT":
      return "bg-sky-50 text-sky-700 border-sky-200";
    case "READY":
      return "bg-emerald-50 text-emerald-700 border-emerald-200";
    case "GAP":
      return "bg-amber-50 text-amber-800 border-amber-200";
    default:
      return "bg-slate-100 text-slate-600 border-slate-200";
  }
}

export default function LandingPreview() {
  const [selected, setSelected] = useState<StageKey>("today");
  const active = STAGES.find((s) => s.key === selected) ?? STAGES[0];

  return (
    <div className="bg-white border border-slate-200 rounded-2xl shadow-sm overflow-hidden">
      <div className="grid grid-cols-1 md:grid-cols-12">
        {/* Authentic Footnote Ops Sidebar Rail */}
        <aside className="md:col-span-3 bg-slate-950 text-slate-100 p-4 flex flex-col justify-between border-b md:border-b-0 md:border-r border-slate-800">
          <div>
            <div className="flex items-center justify-between pb-4 mb-4 border-b border-slate-800">
              <div className="flex items-center gap-2 font-bold text-sm text-white">
                <BrandEmblem size={22} />
                <span>Footnote</span>
              </div>
              <span className="text-[10px] font-semibold uppercase tracking-wider px-2 py-0.5 rounded-full bg-slate-800 text-slate-400 border border-slate-700">
                Ops
              </span>
            </div>

            <div className="px-2 pb-2 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
              Workflow
            </div>
            <div className="flex md:flex-col gap-1 overflow-x-auto pb-1 md:pb-0">
              {STAGES.map((stage) => {
                const isCurrent = stage.key === selected;
                return (
                  <button
                    key={stage.key}
                    type="button"
                    onClick={() => setSelected(stage.key)}
                    className={`flex items-center gap-2.5 px-3 py-2 rounded-lg text-xs text-left transition whitespace-nowrap ${
                      isCurrent
                        ? "bg-slate-900 text-white font-medium border-l-2 border-sky-400"
                        : "text-slate-400 hover:bg-slate-900/60 hover:text-slate-100 border-l-2 border-transparent"
                    }`}
                  >
                    <span className={isCurrent ? "text-sky-400" : "text-slate-500"}>
                      {NAV_ICONS[stage.key]}
                    </span>
                    <span>{stage.navLabel}</span>
                  </button>
                );
              })}
            </div>
          </div>

          <div className="hidden md:block pt-4 mt-6 border-t border-slate-800/80 text-[11px] text-slate-400 space-y-1">
            <div className="flex items-center gap-1.5 text-slate-300 font-medium">
              <CheckCircle2 className="w-3.5 h-3.5 text-sky-400 shrink-0" />
              Interactive UI walkthrough
            </div>
            <p className="text-slate-500 leading-relaxed">
              Click any workflow tab above to inspect how Footnote operates.
            </p>
          </div>
        </aside>

        {/* Authentic Footnote Workspace Canvas */}
        <div className="md:col-span-9 bg-slate-50 flex flex-col">
          {/* Top Context Bar matching OpsHeader */}
          <div className="h-12 bg-white border-b border-slate-200 px-5 flex items-center justify-between gap-4 text-xs">
            <div className="flex items-center gap-2 text-slate-500 truncate">
              <Globe className="w-3.5 h-3.5 text-slate-400 shrink-0" />
              <span className="font-semibold uppercase tracking-wider text-[10px] text-slate-400">
                Website
              </span>
              <span className="px-2 py-0.5 rounded-md border border-slate-200 bg-white text-slate-800 font-medium">
                Acme Corp (acmecorp.com)
              </span>
              <span className="hidden sm:inline text-slate-400">5/7 setup complete</span>
            </div>
            <span className="text-[11px] font-mono text-slate-400 shrink-0">Demo preview</span>
          </div>

          {/* Workspace Body */}
          <div className="p-5 sm:p-6 space-y-5">
            <div>
              <h3 className="text-lg font-bold text-slate-900 tracking-tight">{active.title}</h3>
              <p className="text-xs text-slate-600 mt-0.5">{active.subtitle}</p>
            </div>

            {/* 4-Card KPI Strip matching Today funnel cards */}
            <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
              {active.kpis.map((kpi) => (
                <div
                  key={kpi.step}
                  className="bg-white border border-slate-200 rounded-xl p-3.5 space-y-1"
                >
                  <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                    {kpi.step}
                  </div>
                  <div className="text-base font-bold text-slate-900 tracking-tight">{kpi.metric}</div>
                  <div className="text-[11px] text-slate-500">{kpi.hint}</div>
                </div>
              ))}
            </div>

            {/* Structured Action Rows matching Fix / Today queue */}
            <div className="bg-white border border-slate-200 rounded-xl divide-y divide-slate-100">
              {active.rows.map((row) => (
                <div
                  key={row.title}
                  className="px-4 py-3 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
                >
                  <div className="min-w-0 space-y-0.5">
                    <div className="flex items-center gap-2">
                      <span
                        className={`inline-flex items-center px-1.5 py-0.5 rounded border font-mono text-[10px] font-semibold uppercase shrink-0 ${tagStyle(
                          row.tag
                        )}`}
                      >
                        {row.tag}
                      </span>
                      <span className="text-xs sm:text-sm font-semibold text-slate-900 truncate">
                        {row.title}
                      </span>
                    </div>
                    <p className="text-xs text-slate-500">{row.detail}</p>
                  </div>
                  <span className="inline-flex items-center justify-center px-2.5 py-1 rounded-lg border border-slate-200 bg-slate-50 text-[11px] font-medium text-slate-700 whitespace-nowrap shrink-0">
                    {row.action}
                  </span>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
