"use client";

import Link from "next/link";
import { HelpCircle } from "lucide-react";
import SectionJumpNav from "@/components/SectionJumpNav";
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

      <SectionJumpNav
        ariaLabel="Results sections"
        items={[
          { href: "#overview", label: "KPIs & Trends" },
          { href: "#won-gaps", label: "Won Gaps Proof" },
          { href: "#search", label: "Search & AI Referrals" },
          { href: "#memos", label: "Executive Memos" },
        ]}
      />

      <AnalyticsSection />
      <div className="pt-6 border-t border-slate-200">
        <MemosSection />
      </div>
    </div>
  );
}
