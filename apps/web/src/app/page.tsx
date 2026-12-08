import Link from "next/link";
import {
  AlertTriangle,
  ArrowRight,
  Bot,
  Calculator,
  CheckCircle2,
  Database,
  FileCode2,
  KeyRound,
  Layers,
  Lock,
  Search,
  ShieldCheck,
  Sparkles,
  Zap,
} from "lucide-react";
import LandingPreview from "../components/LandingPreview";

const CAPABILITIES = [
  {
    icon: Search,
    title: "Multi-Engine AI Tracking + Query Fan-Out",
    description:
      "Execute buyer-intent prompts across ChatGPT, Gemini, Google AI Overviews, Perplexity, Claude, and Grok—plus inspect the exact grounded web search sub-queries engines used.",
  },
  {
    icon: AlertTriangle,
    title: "Hallucination & Negative-Drift Guardrails",
    description:
      "Every brand mention is screened deterministically against your Brand Profile, product facts, and banned claims so fabricated offers or shutdown rumors surface immediately.",
  },
  {
    icon: Zap,
    title: "1-Click Website Auto-Calibrate",
    description:
      "Drop in a domain and seed the Brand Profile from homepage metadata, generate and prioritize buyer-intent prompts, and kick off an initial AEO site audit in one step.",
  },
  {
    icon: Bot,
    title: "Edge /llms.txt & AI Crawler Telemetry",
    description:
      "Publish clean Markdown mirrors and canonical /llms.txt guides through Cloudflare Workers while streaming GPTBot, ClaudeBot, and PerplexityBot crawl hits into Footnote.",
  },
  {
    icon: FileCode2,
    title: "Technical AEO & PageSpeed Diagnostics",
    description:
      "Inspect per-bot robots.txt directives, validate Organization/FAQ JSON-LD schema and entity drift, pull Lighthouse mobile metrics, and export developer fix briefs.",
  },
  {
    icon: Layers,
    title: "Closed-Loop Content & Client Portal",
    description:
      "Route visibility gaps from researched brief to human client approval, publish to Ghost or WordPress, and mark gaps Won only when nightly re-runs confirm new citations.",
  },
];

const SECURITY_PILLARS = [
  {
    icon: Database,
    title: "Postgres Row-Level Security",
    detail:
      "Organization and client scoping enforced both in FastAPI dependencies and in Neon Postgres RLS policies.",
  },
  {
    icon: KeyRound,
    title: "AES-256-GCM Secret Vault",
    detail:
      "CMS credentials and OAuth tokens are encrypted at rest via ENCRYPTION_KEY, alongside HS256 Ghost Admin JWT signing.",
  },
  {
    icon: Lock,
    title: "Fail-Closed Route & Storage Gates",
    detail:
      "Unsigned artifact downloads reject unauthenticated requests, and role gates separate the Agency Ops Console from the read-scoped Client Portal.",
  },
];

export default function LandingPage() {
  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 selection:bg-sky-500 selection:text-slate-950 flex flex-col">
      {/* Top Navbar */}
      <header className="border-b border-slate-800/80 bg-slate-950/80 backdrop-blur-md sticky top-0 z-40">
        <div className="max-w-[1440px] mx-auto px-6 h-16 flex items-center justify-between gap-6">
          <Link href="/" className="flex items-center gap-2.5 text-white font-bold tracking-tight text-lg shrink-0">
            <span className="w-8 h-8 rounded-xl bg-slate-900 border border-sky-500/40 flex items-center justify-center text-sky-400 font-black">
              F
            </span>
            <span>Footnote</span>
          </Link>

          <nav className="hidden md:flex items-center gap-7 text-sm text-slate-400">
            <a href="#workflow" className="hover:text-white transition">
              Workflow
            </a>
            <a href="#capabilities" className="hover:text-white transition">
              Capabilities
            </a>
            <a href="#security" className="hover:text-white transition">
              Security
            </a>
            <Link href="/methodology" className="hover:text-white transition inline-flex items-center gap-1.5">
              <Calculator className="w-3.5 h-3.5 text-sky-400" />
              Methodology
            </Link>
          </nav>

          <div className="flex items-center gap-3">
            <Link
              href="/login"
              className="text-xs sm:text-sm text-slate-300 hover:text-white font-medium px-3 py-1.5 rounded-lg hover:bg-slate-900 transition"
            >
              Sign in
            </Link>
            <Link
              href="/ops"
              className="inline-flex items-center gap-1.5 text-xs sm:text-sm bg-white hover:bg-slate-100 text-slate-950 font-semibold px-4 py-2 rounded-xl shadow transition"
            >
              Open Console
              <ArrowRight className="w-3.5 h-3.5" />
            </Link>
          </div>
        </div>
      </header>

      {/* Hero Section — signature subtle aqua-blue atmospheric glow */}
      <section className="relative overflow-hidden pt-16 pb-20 sm:pt-24 sm:pb-24 border-b border-slate-900">
        <div className="absolute inset-0 bg-[radial-gradient(ellipse_75%_65%_at_50%_-10%,rgba(56,189,248,0.22),rgba(15,23,42,0))]" />
        <div className="absolute top-28 right-16 w-80 h-80 bg-cyan-500/10 rounded-full blur-3xl pointer-events-none" />

        <div className="max-w-[1440px] mx-auto px-6 relative z-10 space-y-12">
          <div className="max-w-3xl mx-auto text-center space-y-6">
            <div className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-full bg-sky-500/10 border border-sky-400/25 text-sky-300 text-xs font-semibold">
              <Sparkles className="w-3.5 h-3.5" />
              <span>Answer Engine Optimization &amp; Closed-Loop SEO Infrastructure</span>
            </div>

            <h1 className="text-4xl sm:text-6xl font-extrabold tracking-tight text-white leading-[1.08]">
              Measure, fix, and prove{" "}
              <span className="text-sky-400">how AI engines cite your brand.</span>
            </h1>

            <p className="text-base sm:text-lg text-slate-400 leading-relaxed max-w-2xl mx-auto">
              Footnote connects multi-model visibility collection, technical AI-crawler audits, edge{" "}
              <code className="text-slate-200 font-mono text-sm">/llms.txt</code> serving, editorial content
              production, and client approvals inside one verifiable workspace.
            </p>

            <div className="flex flex-wrap items-center justify-center gap-3.5 pt-2">
              <Link
                href="/login"
                className="inline-flex items-center gap-2 px-6 py-3 rounded-xl bg-sky-500 hover:bg-sky-400 text-slate-950 font-semibold text-sm transition"
              >
                Launch Workspace
                <ArrowRight className="w-4 h-4" />
              </Link>
              <Link
                href="/methodology"
                className="inline-flex items-center gap-2 px-6 py-3 rounded-xl bg-slate-900 hover:bg-slate-800 text-slate-200 border border-slate-700 font-semibold text-sm transition"
              >
                <Calculator className="w-4 h-4 text-sky-400" />
                View Measurement Formulas
              </Link>
            </div>

            <div className="flex flex-wrap items-center justify-center gap-x-6 gap-y-2 pt-3 text-xs text-slate-400">
              <span className="inline-flex items-center gap-1.5">
                <CheckCircle2 className="w-3.5 h-3.5 text-sky-400" />
                Zero silent mock fallbacks
              </span>
              <span className="inline-flex items-center gap-1.5">
                <CheckCircle2 className="w-3.5 h-3.5 text-sky-400" />
                Deterministic Rules v2 + 40/40 eval parity
              </span>
              <span className="inline-flex items-center gap-1.5">
                <CheckCircle2 className="w-3.5 h-3.5 text-sky-400" />
                Separate Ops Console &amp; Client Portal
              </span>
            </div>
          </div>

          {/* Interactive Workflow Preview */}
          <div id="workflow" className="scroll-mt-24">
            <LandingPreview />
          </div>
        </div>
      </section>

      {/* Capabilities Grid */}
      <section id="capabilities" className="py-20 border-b border-slate-900 scroll-mt-20">
        <div className="max-w-[1440px] mx-auto px-6 space-y-12">
          <div className="max-w-2xl space-y-3">
            <div className="text-xs font-semibold uppercase tracking-widest text-sky-400">Platform Capabilities</div>
            <h2 className="text-3xl sm:text-4xl font-bold tracking-tight text-white">
              Built for operators running real AEO retainers—not vanity screenshots.
            </h2>
            <p className="text-sm sm:text-base text-slate-400">
              Every module pairs an automated collector or edge worker with explicit audit trails, sample denominators,
              and role-gated review steps.
            </p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
            {CAPABILITIES.map((cap) => {
              const Icon = cap.icon;
              return (
                <div
                  key={cap.title}
                  className="bg-slate-900/50 border border-slate-800 rounded-2xl p-6 space-y-3.5 hover:border-sky-500/40 transition"
                >
                  <div className="w-10 h-10 rounded-xl border border-sky-500/20 bg-sky-500/10 text-sky-400 flex items-center justify-center">
                    <Icon className="w-5 h-5" />
                  </div>
                  <h3 className="text-lg font-semibold text-white">{cap.title}</h3>
                  <p className="text-sm text-slate-400 leading-relaxed">{cap.description}</p>
                </div>
              );
            })}
          </div>
        </div>
      </section>

      {/* Security & Trust Architecture */}
      <section id="security" className="py-20 bg-slate-900/30 border-b border-slate-900 scroll-mt-20">
        <div className="max-w-[1440px] mx-auto px-6 grid grid-cols-1 lg:grid-cols-12 gap-10 items-center">
          <div className="lg:col-span-5 space-y-4">
            <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-sky-500/10 border border-sky-500/25 text-sky-300 text-xs font-semibold">
              <ShieldCheck className="w-3.5 h-3.5" />
              Defense-in-Depth Architecture
            </div>
            <h2 className="text-3xl font-bold tracking-tight text-white">
              Multi-tenant isolation enforced from FastAPI routes down to Postgres RLS.
            </h2>
            <p className="text-sm sm:text-base text-slate-400 leading-relaxed">
              Agencies and enterprise marketing teams need strict boundaries between client brands, drafts, and
              reporting artifacts. Footnote isolates orgs at every layer.
            </p>
            <div className="pt-2 flex flex-wrap gap-4">
              <Link
                href="/ops"
                className="inline-flex items-center gap-1.5 text-sm font-semibold text-sky-400 hover:text-sky-300 transition"
              >
                Open Agency Ops Console
                <ArrowRight className="w-4 h-4" />
              </Link>
              <Link
                href="/portal"
                className="inline-flex items-center gap-1.5 text-sm font-semibold text-slate-300 hover:text-white transition"
              >
                Client Approval Portal
                <ArrowRight className="w-4 h-4" />
              </Link>
            </div>
          </div>

          <div className="lg:col-span-7 space-y-4">
            {SECURITY_PILLARS.map((pillar) => {
              const Icon = pillar.icon;
              return (
                <div
                  key={pillar.title}
                  className="bg-slate-950/90 border border-slate-800 rounded-2xl p-5 flex items-start gap-4"
                >
                  <div className="w-10 h-10 rounded-xl bg-slate-900 border border-slate-800 flex items-center justify-center shrink-0 text-sky-400">
                    <Icon className="w-5 h-5" />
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
      </section>

      {/* Footer */}
      <footer className="py-10 mt-auto bg-slate-950">
        <div className="max-w-[1440px] mx-auto px-6 flex flex-col sm:flex-row items-center justify-between gap-4 text-xs text-slate-500">
          <div className="flex items-center gap-2.5">
            <span className="w-6 h-6 rounded-lg bg-slate-900 border border-sky-500/40 flex items-center justify-center text-sky-400 font-black text-[11px]">
              F
            </span>
            <span className="font-semibold text-slate-300">Footnote</span>
            <span>· Managed SEO &amp; AEO/GEO Intelligence</span>
          </div>
          <div className="flex items-center gap-6">
            <Link href="/methodology" className="hover:text-slate-300 transition">
              Methodology
            </Link>
            <Link href="/login" className="hover:text-slate-300 transition">
              Sign in
            </Link>
            <Link href="/ops" className="hover:text-slate-300 transition">
              Ops Console
            </Link>
            <Link href="/portal" className="hover:text-slate-300 transition">
              Client Portal
            </Link>
          </div>
        </div>
      </footer>
    </div>
  );
}
