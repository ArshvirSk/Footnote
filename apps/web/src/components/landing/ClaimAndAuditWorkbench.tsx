"use client";

import { useState } from "react";
import { Check, CheckCircle2, FileCode2, Lock, Unlock } from "lucide-react";

type DiffTab = "robots" | "jsonld" | "llms";

interface DraftClaim {
  id: string;
  statement: string;
  sourceUrl: string;
}

const INITIAL_CLAIMS: DraftClaim[] = [
  {
    id: "c1",
    statement: "Executes repeated daily queries across leading AI search and answer engines.",
    sourceUrl: "https://acmecorp.com/methodology#sampling",
  },
  {
    id: "c2",
    statement: "Closes visibility gaps automatically once sustained post-publish runs cite the brand.",
    sourceUrl: "https://acmecorp.com/docs/gap-verification",
  },
];

const DIFF_SNIPPETS: Record<DiffTab, { label: string; rule: string; code: string }> = {
  robots: {
    label: "robots.txt Bots",
    rule: "Longest-match per-crawler rule validation",
    code: `# Verified AI crawler access rules (GPTBot, ClaudeBot, PerplexityBot)
User-agent: GPTBot
Allow: /

User-agent: OAI-SearchBot
Allow: /

User-agent: PerplexityBot
Allow: /

Sitemap: https://acmecorp.com/sitemap.xml`,
  },
  jsonld: {
    label: "JSON-LD Entity",
    rule: "Organization entity alignment & sameAs drift fix",
    code: `{
  "@context": "https://schema.org",
  "@type": "Organization",
  "name": "Acme Corp",
  "url": "https://acmecorp.com",
  "sameAs": [
    "https://github.com/acmecorp",
    "https://www.g2.com/products/acme-corp"
  ]
}`,
  },
  llms: {
    label: "Edge /llms.txt",
    rule: "Served via Cloudflare Worker /feeds proxy",
    code: `# Acme Corp — Canonical AI Overview
> B2B automation & citation-verified workflows.

## Primary Documentation
- [Methodology](https://acmecorp.com/methodology.md): Citation scoring formulas
- [Gap Proof](https://acmecorp.com/docs/gap-verification.md): Closed-loop verification`,
  },
};

/**
 * Interactive side-by-side Footnote workbench:
 * Left: Live Claim Verification Gate locking/unlocking Publish approval.
 * Right: Technical AEO Fix Briefs (robots.txt, JSON-LD, /llms.txt).
 */
export default function ClaimAndAuditWorkbench() {
  const [verifiedMap, setVerifiedMap] = useState<Record<string, boolean>>({
    c1: true,
    c2: false,
  });
  const [activeTab, setActiveTab] = useState<DiffTab>("robots");

  const unverifiedCount = INITIAL_CLAIMS.filter((c) => !verifiedMap[c.id]).length;
  const approvedReady = unverifiedCount === 0;
  const snippet = DIFF_SNIPPETS[activeTab];

  const toggleClaim = (id: string) => {
    setVerifiedMap((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-stretch">
      {/* Left: Interactive Claim Verification Hard Gate */}
      <div className="lg:col-span-6 bg-white border border-slate-200 rounded-2xl overflow-hidden flex flex-col justify-between">
        <div>
          <div className="px-5 py-4 bg-slate-50 border-b border-slate-200 flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className="font-mono text-[10px] uppercase tracking-wider text-slate-500 font-semibold">
                Human Approval Hard Gate
              </div>
              <h3 className="text-sm font-bold text-slate-900">
                Try clicking Verify below to unlock publishing
              </h3>
            </div>
            <span
              className={`font-mono text-[10px] font-semibold px-2.5 py-1 rounded border ${
                approvedReady
                  ? "bg-emerald-50 text-emerald-700 border-emerald-200"
                  : "bg-amber-50 text-amber-800 border-amber-200"
              }`}
            >
              {approvedReady ? "Ready to sign off" : "Verification required"}
            </span>
          </div>

          <div className="p-5 space-y-3">
            {INITIAL_CLAIMS.map((claim, idx) => {
              const isVerified = Boolean(verifiedMap[claim.id]);
              return (
                <div
                  key={claim.id}
                  className={`p-3.5 rounded-xl border transition space-y-2 ${
                    isVerified
                      ? "bg-white border-slate-200"
                      : "bg-amber-50/40 border-amber-200"
                  }`}
                >
                  <div className="flex items-start justify-between gap-3">
                    <div className="space-y-1 min-w-0">
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-[10px] font-bold text-slate-400">
                          CLAIM 0{idx + 1}
                        </span>
                        <span
                          className={`font-mono text-[10px] font-semibold px-1.5 py-0.5 rounded border ${
                            isVerified
                              ? "bg-emerald-50 text-emerald-700 border-emerald-200"
                              : "bg-amber-50 text-amber-800 border-amber-200"
                          }`}
                        >
                          {isVerified ? "Verified (source_used)" : "Needs verification"}
                        </span>
                      </div>
                      <p className="text-xs sm:text-sm font-medium text-slate-900">
                        &ldquo;{claim.statement}&rdquo;
                      </p>
                      <div className="font-mono text-[10px] text-slate-500 truncate">
                        source: {claim.sourceUrl}
                      </div>
                    </div>

                    <button
                      type="button"
                      onClick={() => toggleClaim(claim.id)}
                      className={`inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-xs font-semibold border transition shrink-0 cursor-pointer ${
                        isVerified
                          ? "bg-slate-100 hover:bg-slate-200 text-slate-700 border-slate-200"
                          : "bg-slate-900 hover:bg-slate-800 text-white border-slate-900"
                      }`}
                    >
                      <Check className="w-3.5 h-3.5" />
                      {isVerified ? "Verified" : "Verify"}
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        {/* Live Gate State Footer */}
        <div className="px-5 py-3.5 bg-slate-50 border-t border-slate-200 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2 text-xs">
            {approvedReady ? (
              <>
                <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
                <span className="font-medium text-emerald-800">
                  All claims grounded · Ready for human signoff &amp; WordPress/Feeds publish
                </span>
              </>
            ) : (
              <>
                <Lock className="w-4 h-4 text-amber-700 shrink-0" />
                <span className="font-medium text-amber-900">
                  Approval API stays locked until every claim carries proof
                </span>
              </>
            )}
          </div>

          <span
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold border transition ${
              approvedReady
                ? "bg-emerald-600 text-white border-emerald-600"
                : "bg-slate-200 text-slate-500 border-slate-300"
            }`}
          >
            {approvedReady ? <Unlock className="w-3.5 h-3.5" /> : <Lock className="w-3.5 h-3.5" />}
            {approvedReady ? "Approve & Publish Unlocked" : "Approve Locked"}
          </span>
        </div>
      </div>

      {/* Right: Technical AEO Fix Brief Tabs (robots / JSON-LD / /llms.txt) */}
      <div className="lg:col-span-6 bg-white border border-slate-200 rounded-2xl overflow-hidden flex flex-col justify-between">
        <div>
          <div className="px-5 py-4 bg-slate-50 border-b border-slate-200 flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <FileCode2 className="w-4 h-4 text-slate-700" />
              <div>
                <div className="font-mono text-[10px] uppercase tracking-wider text-slate-500 font-semibold">
                  Developer Fix Brief Export
                </div>
                <h3 className="text-sm font-bold text-slate-900">{snippet.rule}</h3>
              </div>
            </div>

            <div className="inline-flex rounded-lg bg-white border border-slate-200 p-0.5">
              {(["robots", "jsonld", "llms"] as DiffTab[]).map((tab) => (
                <button
                  key={tab}
                  type="button"
                  onClick={() => setActiveTab(tab)}
                  className={`px-2.5 py-1 rounded-md text-[11px] font-medium transition cursor-pointer ${
                    activeTab === tab
                      ? "bg-slate-900 text-white"
                      : "text-slate-600 hover:text-slate-900"
                  }`}
                >
                  {DIFF_SNIPPETS[tab].label}
                </button>
              ))}
            </div>
          </div>

          <div className="p-5">
            <pre className="p-4 rounded-xl bg-slate-950 text-sky-200 font-mono text-xs leading-relaxed overflow-x-auto border border-slate-800">
              {snippet.code}
            </pre>
          </div>
        </div>

        <div className="px-5 py-3.5 bg-slate-50 border-t border-slate-200 flex items-center justify-between gap-3 text-[11px] text-slate-600">
          <span>Footnote never edits live client HTML — developers ship diffs via PR</span>
          <span className="font-mono text-slate-800 font-semibold shrink-0">DRAFT · Re-crawl verified</span>
        </div>
      </div>
    </div>
  );
}
