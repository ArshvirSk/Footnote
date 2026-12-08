"use client";

import Link from "next/link";
import { HelpCircle } from "lucide-react";
import SettingsSection from "@/components/sections/SettingsSection";

export default function SettingsPage() {
  return (
    <div className="space-y-6 w-full">
      <div className="flex items-start justify-between gap-4 flex-wrap">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-3xl font-semibold tracking-tight text-slate-900">Settings</h1>
            <Link href="/methodology" title="Governance, safety caps, and engine baseline documentation" className="text-slate-400 hover:text-slate-700">
              <HelpCircle className="w-4 h-4" />
            </Link>
          </div>
          <p className="text-slate-600 mt-1">
            Manage workspace users, per-client safety caps, AI engine keys &amp; drift baselines, retention daemon, and audit logs.
          </p>
        </div>
      </div>

      <nav aria-label="Settings sections" className="sticky top-14 z-10 bg-slate-50/95 backdrop-blur-xs py-2 border-y border-slate-200 flex flex-wrap gap-3 text-xs font-medium text-slate-600">
        <a href="#users" className="hover:text-slate-900">Users &amp; Roles</a>
        <span className="text-slate-300">|</span>
        <a href="#audit-log" className="hover:text-slate-900">Audit Trail</a>
        <span className="text-slate-300">|</span>
        <a href="#daemon" className="hover:text-slate-900">LLM Spend &amp; Daemon</a>
        <span className="text-slate-300">|</span>
        <a href="#caps" className="hover:text-slate-900">Safety Caps</a>
        <span className="text-slate-300">|</span>
        <a href="#engines" className="hover:text-slate-900">Engines &amp; Drift</a>
      </nav>

      <SettingsSection />
    </div>
  );
}
