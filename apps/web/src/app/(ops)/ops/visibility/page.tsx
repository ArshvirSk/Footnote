"use client";

import Link from "next/link";
import { HelpCircle } from "lucide-react";
import PromptsSection from "@/components/sections/PromptsSection";
import TrackingSection from "@/components/sections/TrackingSection";
import GapsSection from "@/components/sections/GapsSection";

export default function VisibilityPage() {
  return (
    <div className="space-y-8 w-full">
      <div className="flex items-start justify-between gap-4 flex-wrap">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-3xl font-semibold tracking-tight text-slate-900">Visibility</h1>
            <Link href="/methodology" title="How prompts, answers & citations are scored" className="text-slate-400 hover:text-slate-700">
              <HelpCircle className="w-4 h-4" />
            </Link>
          </div>
          <p className="text-slate-600 mt-1">
            Track buyer prompts, inspect live engine runs, audit domain citations, compare competitors, and review detected visibility gaps.
          </p>
        </div>
      </div>

      <nav aria-label="Visibility sections" className="sticky top-14 z-10 bg-slate-50/95 backdrop-blur-xs py-2 border-y border-slate-200 flex flex-wrap gap-3 text-xs font-medium text-slate-600">
        <a href="#prompts" className="hover:text-slate-900">Prompts &amp; Research</a>
        <span className="text-slate-300">|</span>
        <a href="#runs" className="hover:text-slate-900">Collection Runs</a>
        <span className="text-slate-300">|</span>
        <a href="#citations" className="hover:text-slate-900">Citations</a>
        <span className="text-slate-300">|</span>
        <a href="#competitors" className="hover:text-slate-900">Competitors</a>
        <span className="text-slate-300">|</span>
        <a href="#gaps" className="hover:text-slate-900">Gaps &amp; Slips</a>
      </nav>

      <PromptsSection />
      <div className="pt-6 border-t border-slate-200">
        <TrackingSection />
      </div>
      <div className="pt-6 border-t border-slate-200">
        <GapsSection />
      </div>
    </div>
  );
}
