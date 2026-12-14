"use client";

import { useState } from "react";
import Link from "next/link";
import { BrandEmblem, BrandWordmark } from "@/components/BrandMark";
import { BookOpen, Calculator, CheckCircle2, ArrowRight, ShieldCheck } from "lucide-react";

const TOTAL_PROMPTS = 50;
const TOTAL_CITATIONS = 80;

export default function MethodologyPage() {
  const [calcBrandMentions, setCalcBrandMentions] = useState(45);
  const [calcCompetitorMentions, setCalcCompetitorMentions] = useState(55);
  const [calcVisiblePrompts, setCalcVisiblePrompts] = useState(38);
  const [calcBrandCitations, setCalcBrandCitations] = useState(28);

  const calculatedSov =
    calcBrandMentions + calcCompetitorMentions > 0
      ? ((calcBrandMentions / (calcBrandMentions + calcCompetitorMentions)) * 100).toFixed(1)
      : "0.0";

  const calculatedVisibility = ((calcVisiblePrompts / TOTAL_PROMPTS) * 100).toFixed(1);
  const calculatedCitationShare = ((calcBrandCitations / TOTAL_CITATIONS) * 100).toFixed(1);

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

          <div className="flex items-center gap-3">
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

      {/* Hero Section */}
      <section className="pt-14 pb-12 border-b border-slate-200 bg-white">
        <div className="max-w-5xl mx-auto px-6 space-y-4">
          <div className="inline-flex items-center gap-2 font-mono text-[11px] uppercase tracking-wider text-slate-500">
            <span className="px-2 py-0.5 rounded bg-slate-900 text-white font-semibold">SPEC</span>
            <span>Public Measurement Framework</span>
          </div>

          <h1 className="text-3xl sm:text-4xl font-bold tracking-tight text-slate-900 leading-tight">
            Deterministic Metrics for Generative Engine Visibility
          </h1>

          <p className="text-sm sm:text-base text-slate-600 max-w-2xl leading-relaxed">
            Every ratio and trend reported in Footnote is computed from stored engine runs, parsed citations, and explicit denominators—never black-box composites.
          </p>
        </div>
      </section>

      {/* Main Content */}
      <main className="max-w-5xl mx-auto px-6 py-14 space-y-16 flex-1 w-full">
        {/* Section 1: Core Mathematical Definitions */}
        <section className="space-y-6">
          <div>
            <h2 className="text-xl sm:text-2xl font-bold tracking-tight text-slate-900 flex items-center gap-2.5">
              <BookOpen className="w-5 h-5 text-slate-700" />
              Core Metric Definitions
            </h2>
            <p className="text-sm text-slate-600 mt-1">
              Standard formulas utilized across daily batch runs, analytics rollups, and client visibility dashboards.
            </p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
            <div className="bg-white border border-slate-200 rounded-xl p-6 space-y-3.5">
              <div className="flex items-center justify-between">
                <span className="font-mono text-[11px] font-semibold text-slate-500 uppercase tracking-wider">
                  Formula 01
                </span>
                <span className="text-xs px-2 py-0.5 rounded bg-slate-100 border border-slate-200 text-slate-700 font-mono">
                  0.0% – 100.0%
                </span>
              </div>
              <h3 className="text-base font-bold text-slate-900">AI Engine Visibility %</h3>
              <div className="bg-slate-950 p-3 rounded-lg font-mono text-xs text-sky-300">
                Visibility % = (Visible Prompts ÷ Total Tracked Prompts) × 100
              </div>
              <p className="text-xs text-slate-600 leading-relaxed">
                A prompt counts as <strong>visible</strong> on a given day/engine when the brand is affirmatively mentioned in <strong>&ge; 50%</strong> of repeated sample runs (<em>k = 3</em> runs per prompt).
              </p>
            </div>

            <div className="bg-white border border-slate-200 rounded-xl p-6 space-y-3.5">
              <div className="flex items-center justify-between">
                <span className="font-mono text-[11px] font-semibold text-slate-500 uppercase tracking-wider">
                  Formula 02
                </span>
                <span className="text-xs px-2 py-0.5 rounded bg-slate-100 border border-slate-200 text-slate-700 font-mono">
                  SOV Index
                </span>
              </div>
              <h3 className="text-base font-bold text-slate-900">Share of Voice (SOV)</h3>
              <div className="bg-slate-950 p-3 rounded-lg font-mono text-xs text-sky-300">
                SOV % = [ Brand Mentions ÷ (Brand + Competitor Mentions) ] × 100
              </div>
              <p className="text-xs text-slate-600 leading-relaxed">
                Measures relative inclusion within multi-option AI answers against your configured list of competitor brands and domains.
              </p>
            </div>

            <div className="bg-white border border-slate-200 rounded-xl p-6 space-y-3.5">
              <div className="flex items-center justify-between">
                <span className="font-mono text-[11px] font-semibold text-slate-500 uppercase tracking-wider">
                  Formula 03
                </span>
                <span className="text-xs px-2 py-0.5 rounded bg-slate-100 border border-slate-200 text-slate-700 font-mono">
                  Domain Ratio
                </span>
              </div>
              <h3 className="text-base font-bold text-slate-900">Citation Share &amp; Linked Rate</h3>
              <div className="bg-slate-950 p-3 rounded-lg font-mono text-xs text-sky-300">
                Citation Share = Owned Domain Citations ÷ Total Answer Citations
              </div>
              <p className="text-xs text-slate-600 leading-relaxed">
                Tracks source authority. Unlinked mentions carry lower attribution value; <strong>Linked Rate</strong> measures how often mentions include a direct owned-domain citation URL.
              </p>
            </div>

            <div className="bg-white border border-slate-200 rounded-xl p-6 space-y-3.5">
              <div className="flex items-center justify-between">
                <span className="font-mono text-[11px] font-semibold text-slate-500 uppercase tracking-wider">
                  Formula 04
                </span>
                <span className="text-xs px-2 py-0.5 rounded bg-amber-50 border border-amber-200 text-amber-800 font-mono">
                  Delta Signals
                </span>
              </div>
              <h3 className="text-base font-bold text-slate-900">Competitive Gaps &amp; Slips</h3>
              <div className="bg-slate-950 p-3 rounded-lg font-mono text-xs text-sky-300">
                Gap = Competitor Mentioned ∧ Brand Unmentioned
              </div>
              <p className="text-xs text-slate-600 leading-relaxed">
                A <strong>Gap</strong> triggers when competitors are cited while the brand is omitted. A <strong>Slip</strong> flags prompts that were visible in the prior 7-day baseline but dropped out.
              </p>
            </div>
          </div>
        </section>

        {/* Section 2: Interactive Metric Calculator */}
        <section className="bg-white border border-slate-200 rounded-2xl p-6 sm:p-8 space-y-6">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-slate-200 pb-5">
            <div>
              <h2 className="text-xl font-bold tracking-tight text-slate-900 flex items-center gap-2">
                <Calculator className="w-5 h-5 text-slate-700" />
                Interactive Metric Simulator
              </h2>
              <p className="text-xs sm:text-sm text-slate-600 mt-1">
                Explore how mention counts and owned citations move SOV, visibility, and citation share.
              </p>
            </div>

            <span className="font-mono text-[11px] font-semibold text-emerald-700 px-2.5 py-1 rounded bg-emerald-50 border border-emerald-200 shrink-0 self-start sm:self-auto">
              Live Calculation
            </span>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-8">
            <div className="space-y-5">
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

              <div>
                <div className="flex justify-between text-xs font-semibold mb-1.5">
                  <span className="text-slate-700">Prompts Visible (&ge;50% inclusion)</span>
                  <span className="text-slate-900 font-mono">
                    {calcVisiblePrompts} of {TOTAL_PROMPTS}
                  </span>
                </div>
                <input
                  type="range"
                  min="0"
                  max={TOTAL_PROMPTS}
                  value={calcVisiblePrompts}
                  onChange={(e) => setCalcVisiblePrompts(parseInt(e.target.value, 10))}
                  className="w-full accent-slate-900 cursor-pointer"
                />
              </div>

              <div>
                <div className="flex justify-between text-xs font-semibold mb-1.5">
                  <span className="text-slate-700">Verified Brand Citations</span>
                  <span className="text-slate-900 font-mono">
                    {calcBrandCitations} of {TOTAL_CITATIONS} total
                  </span>
                </div>
                <input
                  type="range"
                  min="0"
                  max={TOTAL_CITATIONS}
                  value={calcBrandCitations}
                  onChange={(e) => setCalcBrandCitations(parseInt(e.target.value, 10))}
                  className="w-full accent-slate-900 cursor-pointer"
                />
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div className="p-5 rounded-xl bg-slate-50 border border-slate-200 space-y-1">
                <div className="text-[11px] uppercase font-semibold tracking-wider text-slate-500">Calculated SOV</div>
                <div className="text-3xl font-bold text-slate-900 font-mono">{calculatedSov}%</div>
                <p className="text-xs text-slate-500 pt-1">
                  Brand ratio among {calcBrandMentions + calcCompetitorMentions} total mentions
                </p>
              </div>

              <div className="p-5 rounded-xl bg-slate-50 border border-slate-200 space-y-1">
                <div className="text-[11px] uppercase font-semibold tracking-wider text-slate-500">Visibility Score</div>
                <div className="text-3xl font-bold text-slate-900 font-mono">{calculatedVisibility}%</div>
                <p className="text-xs text-slate-500 pt-1">
                  {calcVisiblePrompts} out of {TOTAL_PROMPTS} tracked prompts
                </p>
              </div>

              <div className="p-5 rounded-xl bg-slate-50 border border-slate-200 space-y-1 sm:col-span-2">
                <div className="text-[11px] uppercase font-semibold tracking-wider text-slate-500">
                  Citation Authority Share
                </div>
                <div className="text-3xl font-bold text-sky-700 font-mono">{calculatedCitationShare}%</div>
                <p className="text-xs text-slate-500 pt-1">
                  {calcBrandCitations} owned citations out of {TOTAL_CITATIONS} total references
                </p>
              </div>
            </div>
          </div>
        </section>

        {/* Section 3: Engine Sampling & Non-Determinism Transparency */}
        <section className="space-y-6">
          <div>
            <h2 className="text-xl font-bold tracking-tight text-slate-900 flex items-center gap-2">
              <ShieldCheck className="w-5 h-5 text-slate-700" />
              Sampling Confidence &amp; Engine Non-Determinism
            </h2>
            <p className="text-sm text-slate-600 mt-1">
              Frontier LLMs exhibit temperature-driven variance. Footnote resolves single-run noise with repeated queries and proof-point attribution.
            </p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
            <div className="p-5 rounded-xl bg-white border border-slate-200 space-y-2.5">
              <div className="text-sm font-bold text-slate-900 flex items-center gap-2">
                <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" /> k-Sample Repeated Runs
              </div>
              <p className="text-xs text-slate-600 leading-relaxed">
                Footnote executes <strong>k = 3</strong> independent repeated queries per prompt every 24 hours with idempotent run keys to measure true probabilistic inclusion.
              </p>
            </div>

            <div className="p-5 rounded-xl bg-white border border-slate-200 space-y-2.5">
              <div className="text-sm font-bold text-slate-900 flex items-center gap-2">
                <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" /> Grounded Source Attribution
              </div>
              <p className="text-xs text-slate-600 leading-relaxed">
                Every cited URL is classified across owned domain, docs, review sites, communities, or editorial media so operators know why answers favor competitors.
              </p>
            </div>

            <div className="p-5 rounded-xl bg-white border border-slate-200 space-y-2.5">
              <div className="text-sm font-bold text-slate-900 flex items-center gap-2">
                <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" /> Strict Demo Separation
              </div>
              <p className="text-xs text-slate-600 leading-relaxed">
                Simulated answers can never land on real client websites, and gap auto-closure excludes synthetic runs while requiring &ge;2 distinct post-publish days.
              </p>
            </div>
          </div>
        </section>
      </main>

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
