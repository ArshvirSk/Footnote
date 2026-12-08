"use client";

import { useState } from "react";
import {
  Activity,
  AlertTriangle,
  Bot,
  CheckCircle2,
  GitCompare,
  Search,
  Sparkles,
  Zap,
} from "lucide-react";

type StageKey = "track" | "diagnose" | "optimize" | "edge" | "prove";

interface StageSpec {
  key: StageKey;
  label: string;
  headline: string;
  caption: string;
  badge: string;
  panelTitle: string;
  bullets: string[];
  codeOrPreview: { label: string; value: string; tone?: "good" | "warn" | "info" }[];
}

const STAGES: StageSpec[] = [
  {
    key: "track",
    label: "1. Track",
    headline: "Multi-engine prompt telemetry + Google query fan-out",
    caption:
      "Execute buyer queries across ChatGPT, Gemini, Google AI Overviews, Perplexity, Claude, and Grok with full citation URLs and extracted web search fan-out queries.",
    badge: "6 Engine Adapters",
    panelTitle: "Prompt Comparison & Fan-Out Snapshot",
    bullets: [
      "Deterministic Rules v2 + LLM mention judging",
      "Captures exact sub-queries engines searched behind the scenes",
      "Side-by-side raw answer diff across models",
    ],
    codeOrPreview: [
      { label: "ChatGPT (gpt-5-search)", value: "Cited #1 · Recommended · Accurate", tone: "good" },
      { label: "Gemini (2.5 Flash Grounded)", value: "Fan-out: \"best soc2 automation\", \"vanta alternatives\"", tone: "info" },
      { label: "Google AI Overview", value: "Competitor cited #1 · Gap flagged", tone: "warn" },
    ],
  },
  {
    key: "diagnose",
    label: "2. Diagnose",
    headline: "Automated brand hallucination & negative-drift guardrails",
    caption:
      "Compare live AI answers against your curated Brand Profile, banned claims, and product facts so misstatements surface the day they appear.",
    badge: "Accuracy Guardrail",
    panelTitle: "Brand Safety & Audit Diagnostics",
    bullets: [
      "Flags banned pricing/compliance claims in model outputs",
      "Detects shutdown or deprecation drift phrases near your brand",
      "Technical audits score robots.txt AI crawler rules, JSON-LD, and PageSpeed",
    ],
    codeOrPreview: [
      { label: "Hallucination Check", value: "0 banned claims · Entity match verified", tone: "good" },
      { label: "robots.txt AI Crawlers", value: "GPTBot Allow · PerplexityBot Allow · ClaudeBot Allow", tone: "good" },
      { label: "JSON-LD & Schema", value: "Organization + FAQPage valid · 94/100 mobile", tone: "info" },
    ],
  },
  {
    key: "optimize",
    label: "3. Optimize",
    headline: "Gap-to-brief editorial pipeline & 1-click website calibration",
    caption:
      "Bootstrap any new domain from scratch with Auto-Calibrate, turn lost visibility gaps into evidence-backed content briefs, and publish straight to Ghost, WordPress, or edge feeds.",
    badge: "Auto-Calibrate",
    panelTitle: "Content & Outreach Pipeline",
    bullets: [
      "1-Click Auto-Calibrate seeds Brand Profile, buyer prompts, and audit",
      "Human-in-the-loop brief review and approval states",
      "Direct CMS adapters + CSV prompt bulk import/export",
    ],
    codeOrPreview: [
      { label: "Auto-Calibrate", value: "Profile seeded · 12 buyer prompts active · Audit 88/100", tone: "good" },
      { label: "Pipeline Status", value: "Gap -> Brief -> Client Approval -> Published", tone: "info" },
      { label: "CMS Connectors", value: "WordPress · Ghost HS256 JWT · Static Feeds", tone: "info" },
    ],
  },
  {
    key: "edge",
    label: "4. Edge Serve",
    headline: "Serve clean /llms.txt & Markdown mirrors from the edge",
    caption:
      "Deliver structured entity summaries and clean markdown snapshots to LLM crawlers at Cloudflare edge speeds while streaming crawler hits straight back to your workspace.",
    badge: "Cloudflare Edge",
    panelTitle: "llms.txt & AI Bot Telemetry",
    bullets: [
      "Auto-generated /llms.txt curated from Brand Profile + published pages",
      "Clean .md mirrors eliminate noisy client-side scripts for bots",
      "Tracks GPTBot, ClaudeBot, PerplexityBot, and OAI-SearchBot hits",
    ],
    codeOrPreview: [
      { label: "Edge /llms.txt", value: "200 OK · Canonical entity summary + 25 resources", tone: "good" },
      { label: "GPTBot (30d hits)", value: "1,420 crawls · 98.4% cache hit", tone: "info" },
      { label: "PerplexityBot (30d)", value: "612 crawls · Clean .md mirror served", tone: "good" },
    ],
  },
  {
    key: "prove",
    label: "5. Prove",
    headline: "Closed-loop verification & client-ready executive dossiers",
    caption:
      "Never guess if content moved the needle. Nightly rollups re-check targeted prompts after publication and mark gaps Won only when live citations confirm.",
    badge: "Closed-Loop Proof",
    panelTitle: "Verified Attribution & Reporting",
    bullets: [
      "Gaps promote from Verified Published to Won on real answer re-runs",
      "Honest separation between live OAuth GSC/GA4 and demo seeds",
      "One-click exportable HTML Executive Dossiers + scoped Client Portal",
    ],
    codeOrPreview: [
      { label: "Nightly Rollup Proof", value: "Gap #104 closed -> Brand cited #2 on Gemini", tone: "good" },
      { label: "Executive Dossier", value: "Authenticated report export (role-scoped)", tone: "info" },
      { label: "Tenant Isolation", value: "Postgres RLS + Signed URL HMAC verification", tone: "good" },
    ],
  },
];

const ICONS: Record<StageKey, React.ReactNode> = {
  track: <Search className="w-4 h-4" />,
  diagnose: <AlertTriangle className="w-4 h-4" />,
  optimize: <Zap className="w-4 h-4" />,
  edge: <Bot className="w-4 h-4" />,
  prove: <CheckCircle2 className="w-4 h-4" />,
};

export default function LandingPreview() {
  const [selected, setSelected] = useState<StageKey>("track");
  const active = STAGES.find((s) => s.key === selected) ?? STAGES[0];

  return (
    <div className="bg-slate-900/90 border border-slate-800 rounded-2xl shadow-2xl overflow-hidden backdrop-blur">
      {/* Stage Switcher Tabs */}
      <div className="border-b border-slate-800 px-3 py-2.5 flex items-center gap-1.5 overflow-x-auto bg-slate-950/60">
        <div className="hidden sm:flex items-center gap-1.5 px-2.5 mr-2 border-r border-slate-800">
          <span className="w-2.5 h-2.5 rounded-full bg-rose-500/80" />
          <span className="w-2.5 h-2.5 rounded-full bg-amber-400/80" />
          <span className="w-2.5 h-2.5 rounded-full bg-emerald-400/80" />
        </div>
        {STAGES.map((stage) => {
          const isCurrent = stage.key === selected;
          return (
            <button
              key={stage.key}
              type="button"
              onClick={() => setSelected(stage.key)}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium transition whitespace-nowrap ${
                isCurrent
                  ? "bg-sky-500 text-slate-950 font-semibold shadow-sm"
                  : "text-slate-400 hover:text-slate-200 hover:bg-slate-800/70"
              }`}
            >
              {ICONS[stage.key]}
              {stage.label}
            </button>
          );
        })}
      </div>

      {/* Preview Body */}
      <div className="p-6 sm:p-8 grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        <div className="lg:col-span-6 space-y-4">
          <div className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-sky-500/10 border border-sky-500/25 text-sky-300 text-xs font-medium">
            <Sparkles className="w-3.5 h-3.5" />
            {active.badge}
          </div>
          <h3 className="text-xl sm:text-2xl font-bold text-white tracking-tight leading-snug">
            {active.headline}
          </h3>
          <p className="text-sm text-slate-400 leading-relaxed">{active.caption}</p>
          <ul className="space-y-2 pt-1">
            {active.bullets.map((b) => (
              <li key={b} className="flex items-start gap-2 text-xs sm:text-sm text-slate-300">
                <CheckCircle2 className="w-4 h-4 text-sky-400 shrink-0 mt-0.5" />
                <span>{b}</span>
              </li>
            ))}
          </ul>
        </div>

        <div className="lg:col-span-6 bg-slate-950 border border-slate-800 rounded-xl p-5 space-y-3">
          <div className="flex items-center justify-between border-b border-slate-800/80 pb-3">
            <div className="flex items-center gap-2 text-xs font-semibold text-slate-200">
              <GitCompare className="w-4 h-4 text-sky-400" />
              {active.panelTitle}
            </div>
            <span className="inline-flex items-center gap-1 text-[11px] font-mono text-slate-500">
              <Activity className="w-3 h-3 text-sky-400" />
              Sample Telemetry
            </span>
          </div>
          <div className="space-y-2.5">
            {active.codeOrPreview.map((row) => (
              <div
                key={row.label}
                className="flex items-center justify-between gap-3 rounded-lg bg-slate-900/90 border border-slate-800/90 px-3.5 py-2.5"
              >
                <span className="text-xs font-medium text-slate-300">{row.label}</span>
                <span
                  className={`text-xs font-mono px-2 py-0.5 rounded border text-right ${
                    row.tone === "good"
                      ? "bg-emerald-500/10 text-emerald-300 border-emerald-500/30"
                      : row.tone === "warn"
                        ? "bg-amber-500/10 text-amber-300 border-amber-500/30"
                        : "bg-sky-500/10 text-sky-300 border-sky-500/30"
                  }`}
                >
                  {row.value}
                </span>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
