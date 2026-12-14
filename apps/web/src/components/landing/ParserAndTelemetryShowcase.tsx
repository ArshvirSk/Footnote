"use client";

import { useState } from "react";
import { AlertCircle, CheckCircle2, Globe } from "lucide-react";

interface EngineCell {
  engine: string;
  runs: boolean[];
  citation: string;
  domainType: "Owned" | "Competitor" | "Community" | "Directory";
}

interface PromptRow {
  query: string;
  funnel: string;
  intent: number;
  cells: EngineCell[];
  status: string;
}

const PROMPT_ROWS: PromptRow[] = [
  {
    query: "How to appear in AI assistant recommendations",
    funnel: "Decision",
    intent: 90,
    status: "Visible · Owned #1",
    cells: [
      { engine: "Chat Assistant", runs: [true, true, true], citation: "acmecorp.com/aeo", domainType: "Owned" },
      { engine: "Search AI", runs: [true, true, false], citation: "acmecorp.com/docs", domainType: "Owned" },
      { engine: "Citation Engine", runs: [true, true, true], citation: "reddit.com/r/SEO", domainType: "Community" },
      { engine: "Real-Time AI", runs: [true, true, false], citation: "acmecorp.com/aeo", domainType: "Owned" },
    ],
  },
  {
    query: "How to choose a CRM for small business?",
    funnel: "Awareness",
    intent: 60,
    status: "Gap Detected",
    cells: [
      { engine: "Chat Assistant", runs: [false, false, false], citation: "rivaltech.io/crm", domainType: "Competitor" },
      { engine: "Search AI", runs: [false, false, false], citation: "g2.com/crm-tools", domainType: "Directory" },
      { engine: "Citation Engine", runs: [false, false, false], citation: "rivaltech.io/guide", domainType: "Competitor" },
      { engine: "Real-Time AI", runs: [true, false, false], citation: "acmecorp.com/crm", domainType: "Owned" },
    ],
  },
  {
    query: "Top AI-powered marketing platforms",
    funnel: "Awareness",
    intent: 55,
    status: "Visibility Slip",
    cells: [
      { engine: "Chat Assistant", runs: [false, false, false], citation: "rivaltech.io/blog", domainType: "Competitor" },
      { engine: "Search AI", runs: [false, false, false], citation: "rivaltech.io/ai", domainType: "Competitor" },
      { engine: "Citation Engine", runs: [true, false, false], citation: "reddit.com/r/martech", domainType: "Community" },
      { engine: "Real-Time AI", runs: [false, false, false], citation: "g2.com/marketing", domainType: "Directory" },
    ],
  },
];

/**
 * Interactive Footnote multi-engine repeatability matrix (k=3 runs per engine)
 * paired with Rules v2 deterministic parsing & fail-closed collection guardrails.
 */
export default function ParserAndTelemetryShowcase() {
  const [selectedPromptIdx, setSelectedPromptIdx] = useState(0);
  const activePrompt = PROMPT_ROWS[selectedPromptIdx];

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-stretch">
      {/* Left: Prompt Matrix & Engine Repeatability */}
      <div className="lg:col-span-7 bg-white border border-slate-200 rounded-2xl overflow-hidden flex flex-col">
        <div className="px-5 py-3.5 bg-slate-50 border-b border-slate-200 flex flex-wrap items-center justify-between gap-2">
          <div>
            <div className="font-mono text-[10px] uppercase tracking-wider text-slate-500 font-semibold">
              Multi-Engine Repeatability Matrix
            </div>
            <div className="text-sm font-bold text-slate-900">
              Repeated daily sampling across engines
            </div>
          </div>
          <span className="font-mono text-[10px] px-2.5 py-1 rounded bg-emerald-50 text-emerald-700 border border-emerald-200 font-semibold">
            Rules v2 Parser · Seeded Demo
          </span>
        </div>

        <div className="divide-y divide-slate-100 flex-1">
          {PROMPT_ROWS.map((row, idx) => {
            const isSelected = idx === selectedPromptIdx;
            const visibleCount = row.cells.filter(
              (c) => c.runs.filter(Boolean).length >= 2
            ).length;
            return (
              <button
                key={row.query}
                type="button"
                onClick={() => setSelectedPromptIdx(idx)}
                className={`w-full text-left px-5 py-4 transition flex flex-col gap-3 ${
                  isSelected ? "bg-sky-50/50" : "hover:bg-slate-50"
                }`}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-sm font-semibold text-slate-900">{row.query}</span>
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-[10px] text-slate-500">
                      {row.funnel}
                    </span>
                    <span
                      className={`font-mono text-[10px] font-semibold px-2 py-0.5 rounded border ${
                        visibleCount >= 2
                          ? "bg-emerald-50 text-emerald-700 border-emerald-200"
                          : "bg-amber-50 text-amber-800 border-amber-200"
                      }`}
                    >
                      {row.status}
                    </span>
                  </div>
                </div>

                {/* 4-engine 3-run dot matrix */}
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                  {row.cells.map((cell) => {
                    const hits = cell.runs.filter(Boolean).length;
                    return (
                      <div
                        key={cell.engine}
                        className="px-2.5 py-2 rounded-lg bg-white border border-slate-200 flex items-center justify-between gap-2"
                      >
                        <span className="text-[11px] font-medium text-slate-700">{cell.engine}</span>
                        <div className="flex items-center gap-1" title={`${hits}/3 runs cited brand`}>
                          {cell.runs.map((hit, i) => (
                            <span
                              key={i}
                              className={`w-2 h-2 rounded-full ${
                                hit ? "bg-emerald-500" : "bg-slate-200"
                              }`}
                            />
                          ))}
                        </div>
                      </div>
                    );
                  })}
                </div>
              </button>
            );
          })}
        </div>
      </div>

      {/* Right: Parsed Citations, Domain Classification & Collection Policy */}
      <div className="lg:col-span-5 bg-white border border-slate-200 rounded-2xl overflow-hidden flex flex-col justify-between">
        <div>
          <div className="px-5 py-3.5 bg-slate-950 text-white border-b border-slate-800 flex items-center justify-between">
            <div>
              <div className="font-mono text-[10px] uppercase tracking-wider text-sky-400">
                Extracted Footnotes
              </div>
              <div className="text-xs font-medium text-slate-200 truncate max-w-[260px]">
                {activePrompt.query}
              </div>
            </div>
            <span className="font-mono text-[10px] text-slate-400">Multi-run check</span>
          </div>

          <div className="p-5 space-y-2.5">
            {activePrompt.cells.map((cell) => {
              const hits = cell.runs.filter(Boolean).length;
              const pass = hits >= 2;
              return (
                <div
                  key={cell.engine}
                  className="p-3 rounded-xl bg-slate-50 border border-slate-200 flex items-center justify-between gap-3 text-xs"
                >
                  <div className="min-w-0 space-y-0.5">
                    <div className="flex items-center gap-1.5">
                      {pass ? (
                        <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600 shrink-0" />
                      ) : (
                        <AlertCircle className="w-3.5 h-3.5 text-amber-600 shrink-0" />
                      )}
                      <span className="font-semibold text-slate-900">{cell.engine}</span>
                      <span className="font-mono text-[10px] text-slate-500">
                        {pass ? "Consistent" : "Gap"}
                      </span>
                    </div>
                    <div className="font-mono text-[11px] text-slate-600 truncate flex items-center gap-1 pl-5">
                      <Globe className="w-3 h-3 text-slate-400 shrink-0" />
                      {cell.citation}
                    </div>
                  </div>
                  <span
                    className={`font-mono text-[10px] font-semibold px-2 py-0.5 rounded border shrink-0 ${
                      cell.domainType === "Owned"
                        ? "bg-emerald-50 text-emerald-700 border-emerald-200"
                        : cell.domainType === "Competitor"
                        ? "bg-amber-50 text-amber-800 border-amber-200"
                        : "bg-white text-slate-600 border-slate-200"
                    }`}
                  >
                    {cell.domainType}
                  </span>
                </div>
              );
            })}
          </div>
        </div>

        {/* Fail-closed cost & simulation boundary strip */}
        <div className="px-5 py-3.5 bg-slate-50 border-t border-slate-200 flex flex-wrap items-center justify-between gap-2 text-[11px]">
          <span className="text-slate-600 font-medium">
            Simulated runs never mix onto real websites
          </span>
          <span className="font-mono text-slate-800 font-semibold">
            Cost preview + Engine Check probe
          </span>
        </div>
      </div>
    </div>
  );
}
