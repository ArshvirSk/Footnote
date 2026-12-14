import Link from "next/link";
import { BrandEmblem, BrandWordmark } from "@/components/BrandMark";
import {
  ArrowRight,
  Calculator,
  Database,
  FileCode2,
  GitBranch,
  KeyRound,
  Lock,
  ShieldCheck,
} from "lucide-react";
import LandingHeroBg from "../components/LandingHeroBg";
import LandingPreview from "../components/LandingPreview";
import ClaimAndAuditWorkbench from "../components/landing/ClaimAndAuditWorkbench";
import LiveAnswerAnatomy from "../components/landing/LiveAnswerAnatomy";
import ParserAndTelemetryShowcase from "../components/landing/ParserAndTelemetryShowcase";

const ECOSYSTEM_GROUPS = [
  {
    label: "Answer Engines",
    items: "Leading AI Assistants & Generative Search Surfaces",
  },
  {
    label: "Search & Analytics",
    items: "Google Search Console · GA4 AI Referrals (optional)",
  },
  {
    label: "Publishing Targets",
    items: "WordPress REST · Hosted Edge Feeds · /llms.txt",
  },
  {
    label: "Core Architecture",
    items: "FastAPI · Next.js · PostgreSQL (pgvector + RLS) · Redis",
  },
];

const SECURITY_PILLARS = [
  {
    icon: Database,
    title: "OpenAPI-Enumerated Tenant Isolation + Postgres RLS",
    detail:
      "Every non-public route enforces organization and client membership in FastAPI and again inside per-request PostgreSQL Row-Level Security contexts across scoped Ops and Portal roles.",
  },
  {
    icon: KeyRound,
    title: "Versioned AES-256-GCM Secret Vault & SSRF Defense",
    detail:
      "WordPress passwords and Google OAuth tokens stay encrypted with versioned key rotation, private/loopback SSRF egress guards, and automatic log redaction.",
  },
  {
    icon: Lock,
    title: "Rotating Cookie Sessions, CSRF & Cost Circuit Breakers",
    detail:
      "httpOnly cookies paired with double-submit CSRF tokens, login lockout rate limits, and hard per-website & global monthly spend caps.",
  },
];

const SECURITY_GUARANTEES = [
  { title: "Fail-Closed Execution", detail: "Zero silent mock fallbacks on live customer websites" },
  { title: "Per-Request Isolation", detail: "Tenant boundaries verified across routes & Postgres RLS" },
  { title: "Preview + Audit Receipt", detail: "Every workflow write shows inputs & outcome trail" },
  { title: "Verified Recovery", detail: "Point-in-time PostgreSQL backup & restore parity checks" },
];

export default function LandingPage() {
  return (
    <div className="min-h-screen bg-slate-50 text-slate-900 flex flex-col">
      {/* Top Navbar */}
      <header className="h-16 bg-white/85 backdrop-blur-md border-b border-slate-200/80 sticky top-0 z-40">
        <div className="max-w-7xl mx-auto px-6 h-full flex items-center justify-between gap-6">
          <Link href="/" className="flex items-center shrink-0" aria-label="Footnote Home">
            <BrandWordmark className="h-7 sm:h-8 w-auto" />
          </Link>

          <nav className="hidden md:flex items-center gap-7 text-sm font-medium text-slate-600">
            <a href="#repeatability" className="hover:text-slate-900 transition">
              Parser &amp; Matrix
            </a>
            <a href="#gates" className="hover:text-slate-900 transition">
              Claim Gate &amp; Fixes
            </a>
            <a href="#workspace" className="hover:text-slate-900 transition">
              Console Preview
            </a>
            <a href="#security" className="hover:text-slate-900 transition">
              Security
            </a>
            <Link href="/methodology" className="hover:text-slate-900 transition inline-flex items-center gap-1.5">
              <Calculator className="w-3.5 h-3.5 text-slate-500" />
              Methodology
            </Link>
          </nav>

          <div className="flex items-center gap-2.5">
            <Link
              href="/login"
              className="text-xs sm:text-sm font-medium text-slate-700 hover:text-slate-900 px-3 py-1.5 rounded-lg border border-transparent hover:border-slate-200 hover:bg-slate-50 transition"
            >
              Sign in
            </Link>
            <Link
              href="/ops"
              className="inline-flex items-center gap-1.5 text-xs sm:text-sm bg-slate-900 hover:bg-slate-800 text-white font-semibold px-4 py-2 rounded-lg shadow-xs transition"
            >
              Open Console
              <ArrowRight className="w-3.5 h-3.5" />
            </Link>
          </div>
        </div>
      </header>

      {/* Section 1: Signature Footnote Hero — Split Copy + Interactive [1] [2] [3] Citation Specimen */}
      <section className="relative overflow-hidden py-14 sm:py-20 bg-white border-b border-slate-200">
        <LandingHeroBg />
        <div className="max-w-7xl mx-auto px-6 relative z-10 grid grid-cols-1 lg:grid-cols-12 gap-10 lg:gap-8 items-center">
          <div className="lg:col-span-6 space-y-6">
            <div className="inline-flex items-center gap-2 px-2.5 py-1 rounded-lg bg-white/95 border border-slate-200 text-[11px] font-mono uppercase tracking-wider text-slate-600 shadow-2xs">
              <span className="px-1.5 py-0.5 rounded bg-slate-900 text-white font-bold">[1]</span>
              <span>Answer Engine Citation Operations</span>
            </div>

            <h1 className="text-4xl sm:text-5xl font-bold tracking-[-0.03em] text-slate-900 leading-[1.07]">
              Own the{" "}
              <span className="inline-flex items-center px-2 py-0.5 mx-0.5 rounded-lg bg-sky-50 border border-sky-200 text-sky-700 font-mono text-3xl sm:text-4xl align-middle">
                [1]
              </span>{" "}
              footnote inside AI answers.
            </h1>

            <p className="text-base sm:text-lg text-slate-600 leading-relaxed max-w-xl">
              Footnote tracks how AI search and answer engines cite your brand, catches where competitors win the
              citation slot, and routes fixes through human-verified publishing.
            </p>

            <div className="flex flex-wrap items-center gap-3">
              <Link
                href="/login"
                className="inline-flex items-center gap-2 px-5 py-2.5 rounded-lg bg-slate-900 hover:bg-slate-800 text-white font-semibold text-sm shadow-xs transition"
              >
                Launch Workspace
                <ArrowRight className="w-4 h-4" />
              </Link>
              <Link
                href="/methodology"
                className="inline-flex items-center gap-2 px-5 py-2.5 rounded-lg bg-white/95 hover:bg-slate-50 text-slate-800 border border-slate-200 font-semibold text-sm shadow-2xs transition"
              >
                <Calculator className="w-4 h-4 text-slate-500" />
                Scoring Methodology
              </Link>
            </div>

            <div className="pt-2 flex flex-wrap items-center gap-x-5 gap-y-2 text-xs font-mono text-slate-500">
              <span>Rules v2 parser</span>
              <span>·</span>
              <span>Zero silent mock fallbacks</span>
              <span>·</span>
              <span>GSC + optional GA4</span>
            </div>
          </div>

          <div className="lg:col-span-6">
            <LiveAnswerAnatomy />
          </div>
        </div>
      </section>

      {/* Section 2: Hairline Infrastructure & Engine Strip */}
      <section className="border-b border-slate-200 bg-white">
        <div className="max-w-7xl mx-auto grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 divide-y sm:divide-y-0 sm:divide-x divide-slate-200">
          {ECOSYSTEM_GROUPS.map((grp) => (
            <div key={grp.label} className="px-6 py-4 space-y-1">
              <div className="font-mono text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                {grp.label}
              </div>
              <div className="text-xs font-medium text-slate-800 leading-relaxed">{grp.items}</div>
            </div>
          ))}
        </div>
      </section>

      {/* Section 3: Interactive k=3 Repeatability Matrix & Citation Taxonomy */}
      <section id="repeatability" className="py-16 sm:py-20 border-b border-slate-200 bg-slate-50 scroll-mt-20">
        <div className="max-w-7xl mx-auto px-6 space-y-8">
          <div className="flex flex-col md:flex-row md:items-end justify-between gap-4">
            <div className="max-w-2xl space-y-2">
              <div className="font-mono text-[11px] uppercase tracking-wider text-sky-700 font-semibold">
                Deterministic Collection &amp; Parsing
              </div>
              <h2 className="text-2xl sm:text-3xl font-bold tracking-tight text-slate-900">
                Inspect every citation, run-by-run, across models.
              </h2>
            </div>
            <p className="text-xs sm:text-sm text-slate-600 max-w-md">
              LLMs shift across temperatures. Footnote samples prompts repeatedly to measure citation consistency and
              classifies every referenced URL into Owned, Competitor, Community, or Directory.
            </p>
          </div>

          <ParserAndTelemetryShowcase />
        </div>
      </section>

      {/* Section 4: Interactive Claim-Verification Gate & Developer Diff Workbench */}
      <section id="gates" className="py-16 sm:py-20 border-b border-slate-200 bg-white scroll-mt-20">
        <div className="max-w-7xl mx-auto px-6 space-y-8">
          <div className="flex flex-col md:flex-row md:items-end justify-between gap-4">
            <div className="max-w-2xl space-y-2">
              <div className="font-mono text-[11px] uppercase tracking-wider text-slate-500 font-semibold">
                Human Gates &amp; Fix Export
              </div>
              <h2 className="text-2xl sm:text-3xl font-bold tracking-tight text-slate-900">
                Never ship unverified claims—or silent site mutations.
              </h2>
            </div>
            <p className="text-xs sm:text-sm text-slate-600 max-w-md">
              Content approval stays blocked in code until claims carry proof, and gaps close only after sustained real
              post-publish citations.
            </p>
          </div>

          <ClaimAndAuditWorkbench />
        </div>
      </section>

      {/* Section 5: Interactive Full Footnote Ops Shell */}
      <section id="workspace" className="py-16 sm:py-20 border-b border-slate-200 bg-slate-50 scroll-mt-20">
        <div className="max-w-7xl mx-auto px-6 space-y-8">
          <div className="flex flex-col md:flex-row md:items-end justify-between gap-4">
            <div className="max-w-2xl space-y-2">
              <div className="font-mono text-[11px] uppercase tracking-wider text-sky-700 font-semibold">
                Ops Console &amp; Client Portal
              </div>
              <h2 className="text-2xl sm:text-3xl font-bold tracking-tight text-slate-900">
                One action queue uniting visibility, technical fixes, content &amp; results.
              </h2>
            </div>
            <Link
              href="/ops"
              className="inline-flex items-center gap-1.5 text-xs sm:text-sm font-semibold text-slate-900 hover:text-sky-700 transition shrink-0"
            >
              Open live Ops Console <ArrowRight className="w-4 h-4" />
            </Link>
          </div>

          <div className="p-1.5 rounded-[22px] bg-slate-200/70 border border-slate-300/70 shadow-sm">
            <LandingPreview />
          </div>
        </div>
      </section>

      {/* Section 6: Dark Security & Verified Engineering Proof Band */}
      <section id="security" className="py-16 sm:py-20 bg-slate-950 text-slate-100 border-b border-slate-800 scroll-mt-20">
        <div className="max-w-7xl mx-auto px-6 space-y-12">
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-10 items-start">
            <div className="lg:col-span-5 space-y-4">
              <div className="inline-flex items-center gap-2 px-2.5 py-1 rounded-md bg-slate-900 border border-slate-800 text-sky-400 text-xs font-mono uppercase tracking-wider">
                <ShieldCheck className="w-3.5 h-3.5" />
                Production Hardening
              </div>
              <h2 className="text-2xl sm:text-3xl font-bold tracking-tight text-white">
                Multi-tenant isolation verified from OpenAPI down to Postgres RLS.
              </h2>
              <p className="text-sm sm:text-base text-slate-400 leading-relaxed">
                Designed for multi-client agencies and SaaS teams requiring strict org boundaries, encrypted OAuth/CMS
                credentials, and automated backup recovery drills.
              </p>
              <div className="pt-2 flex flex-wrap gap-3">
                <Link
                  href="/ops"
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-white hover:bg-slate-100 text-slate-950 text-xs sm:text-sm font-semibold transition"
                >
                  Open Ops Console
                  <ArrowRight className="w-3.5 h-3.5" />
                </Link>
                <Link
                  href="/portal"
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200 text-xs sm:text-sm font-semibold transition"
                >
                  Client Portal
                  <ArrowRight className="w-3.5 h-3.5" />
                </Link>
              </div>
            </div>

            <div className="lg:col-span-7 space-y-4">
              {SECURITY_PILLARS.map((pillar) => {
                const Icon = pillar.icon;
                return (
                  <div
                    key={pillar.title}
                    className="bg-slate-900/70 border border-slate-800 rounded-xl p-5 flex items-start gap-4"
                  >
                    <div className="w-9 h-9 rounded-lg bg-slate-950 border border-slate-800 flex items-center justify-center shrink-0 text-sky-400">
                      <Icon className="w-4 h-4" />
                    </div>
                    <div>
                      <h3 className="text-sm sm:text-base font-semibold text-white">{pillar.title}</h3>
                      <p className="text-xs sm:text-sm text-slate-400 mt-1 leading-relaxed">{pillar.detail}</p>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Hairline Security Guarantees Bar */}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 border border-slate-800 rounded-xl bg-slate-900/50 divide-y sm:divide-y-0 sm:divide-x divide-slate-800">
            {SECURITY_GUARANTEES.map((item) => (
              <div key={item.title} className="p-5 space-y-1.5">
                <div className="font-mono text-xs font-bold text-sky-400 uppercase tracking-wider">{item.title}</div>
                <div className="text-xs text-slate-400 leading-snug">{item.detail}</div>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Section 7: Grounded Closing CTA + Footer */}
      <section className="py-12 bg-white border-b border-slate-200">
        <div className="max-w-7xl mx-auto px-6 flex flex-col md:flex-row md:items-center justify-between gap-6">
          <div className="space-y-1">
            <div className="inline-flex items-center gap-1.5 font-mono text-[11px] uppercase tracking-wider text-sky-700 font-semibold">
              <GitBranch className="w-3.5 h-3.5" />
              Open-Source (AGPL-3.0) · Self-Hostable
            </div>
            <h2 className="text-xl sm:text-2xl font-bold tracking-tight text-slate-900">
              Start tracking buyer prompts and citations in your own workspace.
            </h2>
          </div>
          <div className="flex flex-wrap items-center gap-3 shrink-0">
            <Link
              href="/login"
              className="inline-flex items-center gap-2 px-5 py-2.5 rounded-lg bg-slate-900 hover:bg-slate-800 text-white font-semibold text-sm transition"
            >
              Sign in / Create workspace
              <ArrowRight className="w-4 h-4" />
            </Link>
            <Link
              href="/methodology"
              className="inline-flex items-center gap-2 px-4 py-2.5 rounded-lg bg-white hover:bg-slate-50 border border-slate-200 text-slate-800 font-semibold text-sm transition"
            >
              <FileCode2 className="w-4 h-4 text-slate-500" />
              Read Methodology
            </Link>
          </div>
        </div>
      </section>

      <footer className="py-8 mt-auto bg-slate-50">
        <div className="max-w-7xl mx-auto px-6 flex flex-col sm:flex-row items-center justify-between gap-4 text-xs text-slate-500">
          <div className="flex items-center gap-2.5">
            <BrandEmblem size={22} />
            <span className="font-semibold text-slate-800">Footnote</span>
            <span>· SEO &amp; AEO/GEO Intelligence · AGPL-3.0</span>
          </div>
          <div className="flex items-center gap-6">
            <Link href="/methodology" className="hover:text-slate-900 transition">
              Methodology
            </Link>
            <Link href="/login" className="hover:text-slate-900 transition">
              Sign in
            </Link>
            <Link href="/ops" className="hover:text-slate-900 transition">
              Ops Console
            </Link>
            <Link href="/portal" className="hover:text-slate-900 transition">
              Client Portal
            </Link>
          </div>
        </div>
      </footer>
    </div>
  );
}
