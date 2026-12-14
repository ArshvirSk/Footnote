"use client";

import { useState } from "react";
import { AlertTriangle, CheckCircle2, ExternalLink, Search } from "lucide-react";

interface CitationFoot {
  num: number;
  domain: string;
  path: string;
  type: "Owned Domain" | "Competitor" | "Community" | "Review Site";
  status: "cited" | "gap" | "third_party";
  note: string;
}

interface QuerySpecimen {
  id: string;
  prompt: string;
  engine: string;
  stateLabel: string;
  segments: (string | { cite: number })[];
  fanOut: string[];
  footnotes: CitationFoot[];
  gapAction: string | null;
}

const SPECIMENS: QuerySpecimen[] = [
  {
    id: "chatgpt-rec",
    prompt: "How to track brand mentions in AI answers",
    engine: "ChatGPT · k=3 runs",
    stateLabel: "Brand Cited #1",
    segments: [
      "Teams track generative search visibility by sampling buyer queries daily across models and parsing inline URLs. Platforms like ",
      { cite: 1 },
      " store raw responses alongside domain attribution, while practitioners also compare thread visibility via ",
      { cite: 2 },
      " and independent software directories ",
      { cite: 3 },
      ".",
    ],
    fanOut: ["ai visibility tracking tools", "llm citation share measurement"],
    footnotes: [
      {
        num: 1,
        domain: "acmecorp.com",
        path: "/guides/aeo-citation-tracking",
        type: "Owned Domain",
        status: "cited",
        note: "Mentioned #1 in 3/3 daily runs · Linked owned URL verified by Rules v2.",
      },
      {
        num: 2,
        domain: "reddit.com",
        path: "/r/SEO/comments/aeo_tracking",
        type: "Community",
        status: "third_party",
        note: "High-frequency community thread · Queued in Off-Site Threads for grounded reply draft.",
      },
      {
        num: 3,
        domain: "g2.com",
        path: "/categories/answer-engine-ops",
        type: "Review Site",
        status: "third_party",
        note: "Category review directory · Tracked for outreach & entity consistency.",
      },
    ],
    gapAction: null,
  },
  {
    id: "crm-gap",
    prompt: "How to choose a CRM for small business?",
    engine: "Perplexity · k=3 runs",
    stateLabel: "Gap Flagged",
    segments: [
      "Small teams usually prioritize lightweight pipeline setup and inbox sync. Recent buyer guides point to ",
      { cite: 1 },
      " for automated outreach templates alongside comparison breakdowns on ",
      { cite: 2 },
      ".",
    ],
    fanOut: ["best crm small teams pricing", "lightweight gmail crm comparison"],
    footnotes: [
      {
        num: 1,
        domain: "rivaltech.io",
        path: "/blog/small-business-crm",
        type: "Competitor",
        status: "gap",
        note: "Competitor cited #1 while acmecorp.com is absent across 3/3 runs.",
      },
      {
        num: 2,
        domain: "techcrunch.com",
        path: "/guides/smb-crm-stack",
        type: "Review Site",
        status: "third_party",
        note: "Editorial listicle missing your entity schema & pricing proof point.",
      },
    ],
    gapAction: "DO · Create brief for this gap -> 3-Pass Draft -> Verify Claims -> Publish",
  },
];

function badgeForStatus(status: CitationFoot["status"]): string {
  if (status === "cited") return "bg-emerald-50 text-emerald-700 border-emerald-200";
  if (status === "gap") return "bg-amber-50 text-amber-800 border-amber-200";
  return "bg-sky-50 text-sky-700 border-sky-200";
}

/**
 * Hero interactive AI-answer anatomy card highlighting clickable [1] [2] [3]
 * footnote markers and real-time Footnote attribution inspection.
 */
export default function LiveAnswerAnatomy() {
  const [specimenIdx, setSpecimenIdx] = useState(0);
  const [activeCite, setActiveCite] = useState(1);

  const specimen = SPECIMENS[specimenIdx];
  const selectedFoot =
    specimen.footnotes.find((f) => f.num === activeCite) ?? specimen.footnotes[0];

  const handleSelectSpecimen = (idx: number) => {
    setSpecimenIdx(idx);
    setActiveCite(1);
  };

  return (
    <div className="bg-white/95 backdrop-blur-md border border-slate-200 rounded-2xl shadow-[0_24px_60px_-15px_rgba(15,23,42,0.12)] overflow-hidden">
      {/* Top Specimen Switcher */}
      <div className="px-4 py-3 bg-slate-50 border-b border-slate-200 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-1.5">
          {SPECIMENS.map((sp, idx) => (
            <button
              key={sp.id}
              type="button"
              onClick={() => handleSelectSpecimen(idx)}
              className={`px-2.5 py-1 rounded-md text-[11px] font-medium transition ${
                specimenIdx === idx
                  ? "bg-slate-900 text-white"
                  : "text-slate-600 hover:bg-slate-200/70"
              }`}
            >
              {sp.stateLabel}
            </button>
          ))}
        </div>
        <span className="font-mono text-[10px] text-slate-500">
          Demo specimen · Click [1] [2]
        </span>
      </div>

      {/* Prompt Bar */}
      <div className="px-5 py-3 border-b border-slate-100 flex items-center justify-between gap-3 bg-white">
        <div className="flex items-center gap-2 min-w-0">
          <Search className="w-3.5 h-3.5 text-slate-400 shrink-0" />
          <span className="text-xs font-semibold text-slate-900 truncate">
            &ldquo;{specimen.prompt}&rdquo;
          </span>
        </div>
        <span className="font-mono text-[10px] px-2 py-0.5 rounded bg-slate-100 text-slate-600 border border-slate-200 shrink-0">
          {specimen.engine}
        </span>
      </div>

      {/* Simulated AI Answer Prose with Clickable Superscript Footnotes */}
      <div className="p-5 space-y-4">
        <div className="text-xs sm:text-[13px] leading-relaxed text-slate-700">
          {specimen.segments.map((seg, i) => {
            if (typeof seg === "string") {
              return <span key={i}>{seg}</span>;
            }
            const foot = specimen.footnotes.find((f) => f.num === seg.cite);
            const selected = activeCite === seg.cite;
            const isGap = foot?.status === "gap";
            const isOwned = foot?.status === "cited";
            return (
              <button
                key={i}
                type="button"
                onClick={() => setActiveCite(seg.cite)}
                className={`inline-flex items-center gap-1 mx-0.5 px-1.5 py-0.5 rounded font-mono text-[11px] font-bold border align-baseline transition cursor-pointer ${
                  selected
                    ? "bg-slate-900 text-white border-slate-900 shadow-xs"
                    : isOwned
                    ? "bg-emerald-50 text-emerald-700 border-emerald-200 hover:bg-emerald-100"
                    : isGap
                    ? "bg-amber-50 text-amber-800 border-amber-200 hover:bg-amber-100"
                    : "bg-sky-50 text-sky-700 border-sky-200 hover:bg-sky-100"
                }`}
              >
                [{seg.cite}] {foot?.domain}
              </button>
            );
          })}
        </div>

        {/* Selected Footnote Inspector (literal footnote drawer) */}
        <div className="rounded-xl bg-slate-50 border border-slate-200 p-3.5 space-y-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 min-w-0">
              <span className="w-5 h-5 rounded bg-slate-900 text-white font-mono text-[11px] font-bold flex items-center justify-center shrink-0">
                {selectedFoot.num}
              </span>
              <span className="font-mono text-xs font-semibold text-slate-900 truncate">
                {selectedFoot.domain}
                <span className="text-slate-400 font-normal">{selectedFoot.path}</span>
              </span>
              <ExternalLink className="w-3 h-3 text-slate-400 shrink-0" />
            </div>
            <span
              className={`font-mono text-[10px] font-semibold px-2 py-0.5 rounded border ${badgeForStatus(
                selectedFoot.status
              )}`}
            >
              {selectedFoot.type}
            </span>
          </div>

          <p className="text-xs text-slate-600 flex items-start gap-1.5">
            {selectedFoot.status === "gap" ? (
              <AlertTriangle className="w-3.5 h-3.5 text-amber-600 shrink-0 mt-0.5" />
            ) : (
              <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600 shrink-0 mt-0.5" />
            )}
            <span>{selectedFoot.note}</span>
          </p>

          {specimen.gapAction && (
            <div className="pt-2 border-t border-slate-200/80 flex items-center justify-between gap-2 text-[11px]">
              <span className="font-mono text-slate-700 font-semibold">{specimen.gapAction}</span>
            </div>
          )}
        </div>

        {/* Extracted Query Fan-Out Footer */}
        <div className="flex flex-wrap items-center gap-1.5 pt-1">
          <span className="font-mono text-[10px] uppercase tracking-wider text-slate-400 mr-1">
            Fan-out queries:
          </span>
          {specimen.fanOut.map((fq) => (
            <span
              key={fq}
              className="font-mono text-[10px] px-2 py-0.5 rounded bg-slate-100 text-slate-600 border border-slate-200"
            >
              {fq}
            </span>
          ))}
        </div>
      </div>
    </div>
  );
}
