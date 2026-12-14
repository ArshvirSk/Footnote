"use client";

import Link from "next/link";
import { HelpCircle } from "lucide-react";
import SectionJumpNav from "@/components/SectionJumpNav";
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

      <SectionJumpNav
        ariaLabel="Visibility sections"
        items={[
          { href: "#prompts", label: "Prompts & Research" },
          { href: "#runs", label: "Collection Runs" },
          { href: "#citations", label: "Citations" },
          { href: "#competitors", label: "Competitors" },
          { href: "#gaps", label: "Gaps & Slips" },
        ]}
      />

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
