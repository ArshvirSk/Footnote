"use client";

import Link from "next/link";
import { HelpCircle } from "lucide-react";
import AnalyticsSection from "@/components/sections/AnalyticsSection";
import MemosSection from "@/components/sections/MemosSection";

export default function ResultsPage() {
  return (
    <div className="space-y-8 w-full">
      <div className="flex items-start justify-between gap-4 flex-wrap">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-3xl font-semibold tracking-tight text-slate-900">Results</h1>
            <Link href="/methodology" title="How attribution, won-gap proof, and correlation metrics work" className="text-slate-400 hover:text-slate-700">
              <HelpCircle className="w-4 h-4" />
            </Link>
          </div>
          <p className="text-slate-600 mt-1">
            Measure AI visibility attribution, verified closed-gap proof, organic/AI search referrals, and monthly executive memos.
          </p>
        </div>
      </div>

      <nav aria-label="Results sections" className="sticky top-14 z-10 bg-slate-50/95 backdrop-blur-xs py-2 border-y border-slate-200 flex flex-wrap gap-3 text-xs font-medium text-slate-600">
        <a href="#overview" className="hover:text-slate-900">KPIs &amp; Trends</a>
        <span className="text-slate-300">|</span>
        <a href="#won-gaps" className="hover:text-slate-900">Won Gaps Proof</a>
        <span className="text-slate-300">|</span>
        <a href="#search" className="hover:text-slate-900">Search &amp; AI Referrals</a>
        <span className="text-slate-300">|</span>
        <a href="#memos" className="hover:text-slate-900">Executive Memos</a>
      </nav>

      <AnalyticsSection />
      <div className="pt-6 border-t border-slate-200">
        <MemosSection />
      </div>
    </div>
  );
}
