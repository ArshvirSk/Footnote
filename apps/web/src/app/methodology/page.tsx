"use client";

import { useState } from "react";
import Link from "next/link";
import { BrandEmblem, BrandWordmark } from "@/components/BrandMark";
import {
  ArrowRight,
  BookOpen,
  Calculator,
  CheckCircle2,
  GitBranch,
  Layers,
  ShieldCheck,
  Tag,
} from "lucide-react";

const FORMULA_DEFS = [
  {
    code: "FORMULA 01",
    badge: "0.0% – 100.0%",
    badgeClass: "bg-sky-50 text-sky-700 border-sky-200",
    title: "AI Engine Visibility %",
    equation: "Visibility % = (Visible Prompts / Total Tracked Prompts) * 100",
    example: "Example: 38 visible / 50 tracked = 76.0%",
    detail:
      "A prompt-engine pair counts as visible on a day only when the brand is affirmatively marked in >= 50% of that day's repeated sample runs (k = 3).",
  },
  {
    code: "FORMULA 02",
    badge: "SOV Index",
    badgeClass: "bg-slate-100 text-slate-700 border-slate-200",
    title: "Share of Voice (SOV)",
    equation: "SOV % = [ Brand Mentions / (Brand + Competitor Mentions) ] * 100",
    example: "Example: 45 brand / (45 + 55) = 45.0%",
    detail:
      "Measures relative mindshare inside multi-option AI responses using canonical names, configured aliases, and disambiguated domain references.",
  },
  {
    code: "FORMULA 03",
    badge: "Domain Ratio",
    badgeClass: "bg-emerald-50 text-emerald-700 border-emerald-200",
    title: "Citation Share & Linked Rate",
    equation: "Citation Share = Owned Citations / Total Parsed Answer Citations",
    example: "Example: 28 owned / 80 total citations = 35.0%",
    detail:
      "Separates unlinked brand mentions from direct source authority. Linked Rate records what fraction of brand-present runs include an owned URL footnote.",
  },
  {
    code: "FORMULA 04",
    badge: "Delta Signals",
    badgeClass: "bg-amber-50 text-amber-800 border-amber-200",
    title: "Competitive Gaps & Visibility Slips",
    equation: "Gap = (Competitor Cited) AND (Brand Absent or < 50% Runs)",
    example: "Slip = Visible in prior 7d baseline -> Absent in latest 7d",
    detail:
      "Gaps prioritize where buyers see competitors instead of your brand. Slips surface sudden prompt losses after model or retrieval updates.",
  },
];

const MARKING_RULES = [
  {
    badge: "OWNED",
    badgeClass: "bg-emerald-50 text-emerald-700 border-emerald-200",
    title: "Owned Domain & Alias Match",
    rule: "Resolves canonical brand URLs, subdomains, misspellings, and configured brand aliases.",
    output: "brand_mentioned = true, is_brand_owned = true",
  },
  {
    badge: "COMPETITOR",
    badgeClass: "bg-rose-50 text-rose-700 border-rose-200",
    title: "Competitor Citation & Position",
    rule: "Tracks competitor brands & domains with list-position ordering (#1, #2, ...) to compute rank gaps.",
    output: "competitor_mentioned = true, gap_candidate",
  },
  {
    badge: "TAXONOMY",
    badgeClass: "bg-sky-50 text-sky-700 border-sky-200",
    title: "Source Classification Marks",
    rule: "Labels every cited URL across Owned, Docs, Review Site, Community, Publisher, or Other.",
    output: "answer_citations.domain_type",
  },
  {
    badge: "GUARDRAIL",
    badgeClass: "bg-amber-50 text-amber-800 border-amber-200",
    title: "Negative Drift & Banned Claims",
    rule: "Cross-checks response context against Brand Profile banned phrases, pricing facts, and deprecation signals.",
    output: "hallucination_flag -> Fix Queue",
  },
];

const GAP_TRANSITIONS = [
  {
    step: "01",
    state: "OPEN GAP",
    pill: "bg-amber-50 text-amber-800 border-amber-200",
    detail: "Competitor cited while brand omitted or slipped from trailing 7d window.",
  },
  {
    step: "02",
    state: "BRIEF -> DRAFT",
    pill: "bg-slate-100 text-slate-800 border-slate-300",
    detail: "Linked content item progresses through 3-pass drafting; each claim must be sourced.",
  },
  {
    step: "03",
    state: "PUBLISHED",
    pill: "bg-sky-50 text-sky-700 border-sky-200",
    detail: "Human approval signed off; live HTTP, canonical tag & JSON-LD schema verified.",
  },
  {
    step: "04",
    state: "WON GAP",
    pill: "bg-emerald-50 text-emerald-700 border-emerald-200",
    detail: "Real (non-demo) runs cite brand >= 50% across >= 2 distinct post-publish days.",
  },
];

export default function MethodologyPage() {
  const [calcBrandMentions, setCalcBrandMentions] = useState(45);
  const [calcCompetitorMentions, setCalcCompetitorMentions] = useState(55);
  const [calcVisiblePrompts, setCalcVisiblePrompts] = useState(38);
  const [calcTotalPrompts, setCalcTotalPrompts] = useState(50);
  const [calcBrandCitations, setCalcBrandCitations] = useState(28);
  const [calcTotalCitations, setCalcTotalCitations] = useState(80);

  const safeVisible = Math.min(calcVisiblePrompts, calcTotalPrompts);
  const safeBrandCitations = Math.min(calcBrandCitations, calcTotalCitations);

  const calculatedSov =
    calcBrandMentions + calcCompetitorMentions > 0
      ? ((calcBrandMentions / (calcBrandMentions + calcCompetitorMentions)) * 100).toFixed(1)
      : "0.0";

  const calculatedVisibility =
    calcTotalPrompts > 0 ? ((safeVisible / calcTotalPrompts) * 100).toFixed(1) : "0.0";

  const calculatedCitationShare =
    calcTotalCitations > 0 ? ((safeBrandCitations / calcTotalCitations) * 100).toFixed(1) : "0.0";

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900 font-sans antialiased flex flex-col">
      {/* Top Navigation */}
      <header className="h-16 border-b border-slate-200 bg-white/95 backdrop-blur sticky top-0 z-40">
        <div className="max-w-7xl mx-auto px-6 h-full flex items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <Link href="/" className="flex items-center shrink-0" aria-label="Footnote Home">
              <BrandWordmark className="h-7 sm:h-8 w-auto" />
            </Link>
            <span className="text-[11px] font-mono uppercase tracking-wider px-2.5 py-0.5 rounded bg-slate-100 text-slate-600 border border-slate-200">
              Methodology
            </span>
          </div>

          <nav className="hidden md:flex items-center gap-6 text-xs font-medium text-slate-600">
            <a href="#formulas" className="hover:text-slate-900 transition">Formulas</a>
            <a href="#marking" className="hover:text-slate-900 transition">Marking Rules</a>
            <a href="#gap-proof" className="hover:text-slate-900 transition">Gap Proof</a>
            <a href="#simulator" className="hover:text-slate-900 transition">Simulator</a>
          </nav>

          <div className="flex items-center gap-2.5">
            <Link
              href="/login"
              className="text-xs sm:text-sm text-slate-600 hover:text-slate-900 font-medium px-3 py-1.5 transition"
            >
              Sign in
            </Link>
            <Link
              href="/ops"
              className="inline-flex items-center gap-1.5 text-xs sm:text-sm bg-slate-900 hover:bg-slate-800 text-white font-semibold px-4 py-2 rounded-lg transition"
            >
              Open Console
              <ArrowRight className="w-3.5 h-3.5" />
            </Link>
          </div>
        </div>
      </header>

      {/* Blueprint Header Section */}
      <section
        className="relative overflow-hidden pt-14 pb-12 border-b border-slate-200 bg-white"
        style={{
          backgroundImage:
            "radial-gradient(60% 60% at 85% 0%, rgba(56, 189, 248, 0.10), transparent 70%), linear-gradient(to right, rgba(148, 163, 184, 0.12) 1px, transparent 1px), linear-gradient(to bottom, rgba(148, 163, 184, 0.12) 1px, transparent 1px)",
          backgroundSize: "100% 100%, 36px 36px, 36px 36px",
        }}
      >
        <div className="max-w-6xl mx-auto px-6 space-y-8">
          <div className="max-w-3xl space-y-4">
            <div className="inline-flex items-center gap-2 font-mono text-[11px] uppercase tracking-wider text-slate-500">
              <span className="px-2 py-0.5 rounded bg-slate-900 text-white font-semibold">SPEC</span>
              <span>Public Measurement &amp; Marking Framework</span>
            </div>

            <h1 className="text-3xl sm:text-5xl font-bold tracking-tight text-slate-900 leading-[1.08]">
              Deterministic Metrics &amp; Citation Marking
            </h1>

            <p className="text-sm sm:text-base text-slate-600 leading-relaxed">
              Every visibility score, domain classification mark, and closed-gap win in Footnote is computed from stored
              sample runs, parsed citation URLs, and explicit denominators—never opaque composites.
            </p>
          </div>

          {/* 4-Cell Spec Bar */}
          <div className="grid grid-cols-2 lg:grid-cols-4 bg-white/95 border border-slate-200 rounded-xl divide-y lg:divide-y-0 lg:divide-x divide-slate-200 shadow-2xs">
            <div className="p-4 space-y-0.5">
              <div className="font-mono text-[10px] uppercase tracking-wider text-slate-400">Sampling Cadence</div>
              <div className="font-mono text-sm font-bold text-slate-900">k = 3 runs / day</div>
            </div>
            <div className="p-4 space-y-0.5">
              <div className="font-mono text-[10px] uppercase tracking-wider text-slate-400">Visibility Bar</div>
              <div className="font-mono text-sm font-bold text-slate-900">&ge; 50% run inclusion</div>
            </div>
            <div className="p-4 space-y-0.5">
              <div className="font-mono text-[10px] uppercase tracking-wider text-slate-400">Primary Judge</div>
              <div className="font-mono text-sm font-bold text-slate-900">Rules v2 Deterministic</div>
            </div>
            <div className="p-4 space-y-0.5">
              <div className="font-mono text-[10px] uppercase tracking-wider text-slate-400">Synthetic Separation</div>
              <div className="font-mono text-sm font-bold text-emerald-700">Excluded from proof</div>
            </div>
          </div>
        </div>
      </section>

      {/* Main Content */}
      <main className="max-w-6xl mx-auto px-6 py-14 space-y-16 flex-1 w-full">
        {/* Section 1: Core Mathematical Definitions */}
        <section id="formulas" className="space-y-6 scroll-mt-24">
          <div>
            <h2 className="text-xl sm:text-2xl font-bold tracking-tight text-slate-900 flex items-center gap-2.5">
              <BookOpen className="w-5 h-5 text-slate-700" />
              Core Metric Definitions
            </h2>
            <p className="text-sm text-slate-600 mt-1">
              Standard formulas powering daily batch rollups, Tracking matrices, Results charts, and Executive Dossiers.
            </p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
            {FORMULA_DEFS.map((item) => (
              <div
                key={item.code}
                className="bg-white border border-slate-200 rounded-xl p-6 space-y-3.5 flex flex-col justify-between"
              >
                <div className="space-y-3">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-[11px] font-semibold text-slate-500 uppercase tracking-wider">
                      {item.code}
                    </span>
                    <span className={`text-[11px] px-2 py-0.5 rounded border font-mono font-medium ${item.badgeClass}`}>
                      {item.badge}
                    </span>
                  </div>
                  <h3 className="text-base font-bold text-slate-900">{item.title}</h3>
                  <div className="bg-slate-950 border border-slate-800 px-3.5 py-2.5 rounded-lg font-mono text-[11px] sm:text-xs text-sky-300 overflow-x-auto whitespace-nowrap">
                    {item.equation}
                  </div>
                  <p className="text-xs text-slate-600 leading-relaxed">{item.detail}</p>
                </div>
                <div className="pt-2.5 border-t border-slate-100 font-mono text-[11px] text-slate-500">
                  {item.example}
                </div>
              </div>
            ))}
          </div>
        </section>

        {/* Section 2: Answer Parsing & Marking Rules */}
        <section id="marking" className="space-y-6 scroll-mt-24">
          <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-3">
            <div>
              <h2 className="text-xl sm:text-2xl font-bold tracking-tight text-slate-900 flex items-center gap-2.5">
                <Tag className="w-5 h-5 text-slate-700" />
                How Every AI Answer Is Marked (<code className="font-mono text-lg">Rules v2</code>)
              </h2>
              <p className="text-sm text-slate-600 mt-1">
                Deterministic extraction ensures entity aliases, common-word brands, redirect-stripped citations, and negative drift are scored consistently.
              </p>
            </div>
            <span className="font-mono text-[11px] px-2.5 py-1 rounded bg-white border border-slate-200 text-slate-600 shrink-0 self-start sm:self-auto">
              40/40 Golden Set Gate
            </span>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {MARKING_RULES.map((rule) => (
              <div
                key={rule.badge}
                className="bg-white border border-slate-200 rounded-xl p-5 space-y-2.5 flex flex-col justify-between"
              >
                <div className="space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <h3 className="text-sm font-bold text-slate-900">{rule.title}</h3>
                    <span className={`font-mono text-[10px] font-bold px-2 py-0.5 rounded border ${rule.badgeClass}`}>
                      {rule.badge}
                    </span>
                  </div>
                  <p className="text-xs text-slate-600 leading-relaxed">{rule.rule}</p>
                </div>
                <div className="px-3 py-1.5 rounded-lg bg-slate-50 border border-slate-200 font-mono text-[11px] text-slate-700">
                  {rule.output}
                </div>
              </div>
            ))}
          </div>
        </section>

        {/* Section 3: Closed-Loop Gap Proof Transitions */}
        <section id="gap-proof" className="bg-white border border-slate-200 rounded-2xl p-6 sm:p-8 space-y-6 scroll-mt-24">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-slate-200 pb-5">
            <div>
              <h2 className="text-xl font-bold tracking-tight text-slate-900 flex items-center gap-2">
                <GitBranch className="w-5 h-5 text-slate-700" />
                Closed-Loop Gap Lifecycle &amp; Auto-Win Proof
              </h2>
              <p className="text-xs sm:text-sm text-slate-600 mt-1">
                Publishing a draft never marks a gap Won on faith—live post-publish answer runs must verify real citations.
              </p>
            </div>
            <span className="font-mono text-[11px] px-2.5 py-1 rounded bg-emerald-50 text-emerald-700 border border-emerald-200 font-semibold shrink-0 self-start sm:self-auto">
              Simulated Runs Excluded
            </span>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            {GAP_TRANSITIONS.map((stage) => (
              <div key={stage.step} className="p-4 rounded-xl bg-slate-50 border border-slate-200 space-y-2.5">
                <div className="flex items-center justify-between">
                  <span className="font-mono text-xs font-bold text-slate-400">{stage.step}</span>
                  <span className={`font-mono text-[10px] font-bold px-2 py-0.5 rounded border ${stage.pill}`}>
                    {stage.state}
                  </span>
                </div>
                <p className="text-xs text-slate-600 leading-relaxed">{stage.detail}</p>
              </div>
            ))}
          </div>
        </section>

        {/* Section 4: Interactive Metric Calculator */}
        <section id="simulator" className="bg-white border border-slate-200 rounded-2xl p-6 sm:p-8 space-y-6 scroll-mt-24">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-slate-200 pb-5">
            <div>
              <h2 className="text-xl font-bold tracking-tight text-slate-900 flex items-center gap-2">
                <Calculator className="w-5 h-5 text-slate-700" />
                Interactive Metric Simulator
              </h2>
              <p className="text-xs sm:text-sm text-slate-600 mt-1">
                Adjust mention runs, prompt visibility counts, and citations to preview how rollup ratios update.
              </p>
            </div>

            <span className="font-mono text-[11px] font-semibold text-sky-700 px-2.5 py-1 rounded bg-sky-50 border border-sky-200 shrink-0 self-start sm:self-auto">
              Interactive Calculation
            </span>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 items-center">
            <div className="lg:col-span-6 space-y-4">
              <div>
                <div className="flex justify-between text-xs font-semibold mb-1.5">
                  <span className="text-slate-700">Brand Mentions</span>
                  <span className="text-slate-900 font-mono">{calcBrandMentions} runs</span>
                </div>
                <input
                  type="range"
                  min="0"
                  max="150"
                  value={calcBrandMentions}
                  onChange={(e) => setCalcBrandMentions(parseInt(e.target.value, 10))}
                  className="w-full accent-slate-900 cursor-pointer"
                />
              </div>

              <div>
                <div className="flex justify-between text-xs font-semibold mb-1.5">
                  <span className="text-slate-700">Competitor Mentions</span>
                  <span className="text-slate-900 font-mono">{calcCompetitorMentions} runs</span>
                </div>
                <input
                  type="range"
                  min="0"
                  max="150"
                  value={calcCompetitorMentions}
                  onChange={(e) => setCalcCompetitorMentions(parseInt(e.target.value, 10))}
                  className="w-full accent-slate-900 cursor-pointer"
                />
              </div>

              <div className="grid grid-cols-2 gap-4">
                <div>
                  <div className="flex justify-between text-xs font-semibold mb-1.5">
                    <span className="text-slate-700">Visible Prompts</span>
                    <span className="text-slate-900 font-mono">{safeVisible}</span>
                  </div>
                  <input
                    type="range"
                    min="0"
                    max={calcTotalPrompts}
                    value={safeVisible}
                    onChange={(e) => setCalcVisiblePrompts(parseInt(e.target.value, 10))}
                    className="w-full accent-slate-900 cursor-pointer"
                  />
                </div>
                <div>
                  <div className="flex justify-between text-xs font-semibold mb-1.5">
                    <span className="text-slate-700">Total Prompts</span>
                    <span className="text-slate-900 font-mono">{calcTotalPrompts}</span>
                  </div>
                  <input
                    type="range"
                    min="10"
                    max="125"
                    value={calcTotalPrompts}
                    onChange={(e) => setCalcTotalPrompts(parseInt(e.target.value, 10))}
                    className="w-full accent-slate-900 cursor-pointer"
                  />
                </div>
              </div>

              <div className="grid grid-cols-2 gap-4">
                <div>
                  <div className="flex justify-between text-xs font-semibold mb-1.5">
                    <span className="text-slate-700">Owned Citations</span>
                    <span className="text-slate-900 font-mono">{safeBrandCitations}</span>
                  </div>
                  <input
                    type="range"
                    min="0"
                    max={calcTotalCitations}
                    value={safeBrandCitations}
                    onChange={(e) => setCalcBrandCitations(parseInt(e.target.value, 10))}
                    className="w-full accent-slate-900 cursor-pointer"
                  />
                </div>
                <div>
                  <div className="flex justify-between text-xs font-semibold mb-1.5">
                    <span className="text-slate-700">Total Citations</span>
                    <span className="text-slate-900 font-mono">{calcTotalCitations}</span>
                  </div>
                  <input
                    type="range"
                    min="10"
                    max="200"
                    value={calcTotalCitations}
                    onChange={(e) => setCalcTotalCitations(parseInt(e.target.value, 10))}
                    className="w-full accent-slate-900 cursor-pointer"
                  />
                </div>
              </div>
            </div>

            <div className="lg:col-span-6 grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div className="p-5 rounded-xl bg-slate-50 border border-slate-200 space-y-1">
                <div className="font-mono text-[10px] uppercase font-semibold tracking-wider text-slate-500">
                  Calculated SOV
                </div>
                <div className="text-3xl font-bold text-slate-900 font-mono">{calculatedSov}%</div>
                <p className="text-xs text-slate-500 pt-1">
                  Brand ratio among {calcBrandMentions + calcCompetitorMentions} total mentions
                </p>
              </div>

              <div className="p-5 rounded-xl bg-slate-50 border border-slate-200 space-y-1">
                <div className="font-mono text-[10px] uppercase font-semibold tracking-wider text-slate-500">
                  Visibility Score
                </div>
                <div className="text-3xl font-bold text-slate-900 font-mono">{calculatedVisibility}%</div>
                <p className="text-xs text-slate-500 pt-1">
                  {safeVisible} of {calcTotalPrompts} tracked prompts (&ge;50% inclusion)
                </p>
              </div>

              <div className="p-5 rounded-xl bg-slate-950 text-white border border-slate-800 space-y-1 sm:col-span-2">
                <div className="font-mono text-[10px] uppercase font-semibold tracking-wider text-slate-400">
                  Citation Authority Share
                </div>
                <div className="text-3xl font-bold text-sky-400 font-mono">{calculatedCitationShare}%</div>
                <p className="text-xs text-slate-400 pt-1">
                  {safeBrandCitations} owned citations out of {calcTotalCitations} total references parsed
                </p>
              </div>
            </div>
          </div>
        </section>
      </main>

      {/* Section 5: High-Contrast Sampling & Trust Guarantees */}
      <section className="py-14 bg-slate-950 text-slate-100 border-t border-slate-800">
        <div className="max-w-6xl mx-auto px-6 space-y-8">
          <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4">
            <div>
              <div className="inline-flex items-center gap-2 font-mono text-[11px] uppercase tracking-wider text-sky-400 mb-2">
                <ShieldCheck className="w-3.5 h-3.5" />
                Auditability Guarantees
              </div>
              <h2 className="text-2xl font-bold tracking-tight text-white">
                Built so every reported metric can be traced to raw text.
              </h2>
            </div>
            <Link
              href="/ops"
              className="inline-flex items-center gap-1.5 text-xs font-semibold text-white bg-slate-800 hover:bg-slate-700 border border-slate-700 px-4 py-2 rounded-lg transition shrink-0 self-start sm:self-auto"
            >
              Inspect live runs in Ops
              <ArrowRight className="w-3.5 h-3.5" />
            </Link>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
            <div className="p-5 rounded-xl bg-slate-900/70 border border-slate-800 space-y-2.5">
              <div className="text-sm font-bold text-white flex items-center gap-2">
                <CheckCircle2 className="w-4 h-4 text-sky-400 shrink-0" /> k-Sample Repeatability
              </div>
              <p className="text-xs text-slate-400 leading-relaxed">
                Footnote runs repeated daily queries with idempotent keys so single-shot LLM temperature swings never distort trends.
              </p>
            </div>

            <div className="p-5 rounded-xl bg-slate-900/70 border border-slate-800 space-y-2.5">
              <div className="text-sm font-bold text-white flex items-center gap-2">
                <Layers className="w-4 h-4 text-sky-400 shrink-0" /> Claim &amp; Waiver Receipts
              </div>
              <p className="text-xs text-slate-400 leading-relaxed">
                Draft claims store exact source URLs or signed waivers alongside user ID and timestamp before approval unlocks.
              </p>
            </div>

            <div className="p-5 rounded-xl bg-slate-900/70 border border-slate-800 space-y-2.5">
              <div className="text-sm font-bold text-white flex items-center gap-2">
                <ShieldCheck className="w-4 h-4 text-emerald-400 shrink-0" /> Strict Demo Separation
              </div>
              <p className="text-xs text-slate-400 leading-relaxed">
                Simulated runs cannot be written to live customer sites, and Search Console/GA4 charts visibly label every data source.
              </p>
            </div>
          </div>
        </div>
      </section>

      {/* Footer */}
      <footer className="border-t border-slate-200 bg-white py-8 text-slate-500 text-xs">
        <div className="max-w-7xl mx-auto px-6 flex flex-col sm:flex-row items-center justify-between gap-4">
          <div className="flex items-center gap-2">
            <BrandEmblem size={20} />
            <span className="font-semibold text-slate-800">Footnote</span>
            <span>· Open AEO/GEO Measurement Framework</span>
          </div>
          <div className="flex items-center gap-6">
            <Link href="/" className="hover:text-slate-900 transition">Home</Link>
            <Link href="/ops" className="hover:text-slate-900 transition">Ops Console</Link>
            <Link href="/login" className="hover:text-slate-900 transition">Sign in</Link>
          </div>
        </div>
      </footer>
    </div>
  );
}
