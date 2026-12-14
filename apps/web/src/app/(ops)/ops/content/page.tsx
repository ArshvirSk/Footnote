"use client";

import Link from "next/link";
import { HelpCircle } from "lucide-react";
import SectionJumpNav from "@/components/SectionJumpNav";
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

      <SectionJumpNav
        ariaLabel="Content sections"
        items={[
          { href: "#pipeline", label: "Pipeline" },
          { href: "#approvals", label: "Approvals" },
          { href: "#decay", label: "Published & Decay" },
          { href: "#offsite", label: "Off-Site Threads" },
          { href: "#outreach", label: "PR Outreach" },
        ]}
      />

      <PipelineSection />
      <div className="pt-6 border-t border-slate-200">
        <OffSiteSection />
      </div>
    </div>
  );
}
