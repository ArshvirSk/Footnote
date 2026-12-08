"use client";

import Link from "next/link";
import { HelpCircle } from "lucide-react";
import PipelineSection from "@/components/sections/PipelineSection";
import OffSiteSection from "@/components/sections/OffSiteSection";

export default function ContentPage() {
  return (
    <div className="space-y-8 w-full">
      <div className="flex items-start justify-between gap-4 flex-wrap">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-3xl font-semibold tracking-tight text-slate-900">Content</h1>
            <Link href="/methodology" title="How grounded content creation & signoff gates work" className="text-slate-400 hover:text-slate-700">
              <HelpCircle className="w-4 h-4" />
            </Link>
          </div>
          <p className="text-slate-600 mt-1">
            Manage content briefs, 3-pass AI drafts, approval gates, publishing status, decay refreshes, off-site threads, and PR outreach.
          </p>
        </div>
      </div>

      <nav aria-label="Content sections" className="sticky top-14 z-10 bg-slate-50/95 backdrop-blur-xs py-2 border-y border-slate-200 flex flex-wrap gap-3 text-xs font-medium text-slate-600">
        <a href="#pipeline" className="hover:text-slate-900">Pipeline</a>
        <span className="text-slate-300">|</span>
        <a href="#approvals" className="hover:text-slate-900">Approvals</a>
        <span className="text-slate-300">|</span>
        <a href="#decay" className="hover:text-slate-900">Published &amp; Decay</a>
        <span className="text-slate-300">|</span>
        <a href="#offsite" className="hover:text-slate-900">Off-Site Threads</a>
        <span className="text-slate-300">|</span>
        <a href="#outreach" className="hover:text-slate-900">PR Outreach</a>
      </nav>

      <PipelineSection />
      <div className="pt-6 border-t border-slate-200">
        <OffSiteSection />
      </div>
    </div>
  );
}
