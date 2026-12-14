"use client";

import Link from "next/link";
import { HelpCircle } from "lucide-react";
import SectionJumpNav from "@/components/SectionJumpNav";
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

      <SectionJumpNav
        ariaLabel="Settings sections"
        items={[
          { href: "#users", label: "Users & Roles" },
          { href: "#audit-log", label: "Audit Trail" },
          { href: "#daemon", label: "LLM Spend & Daemon" },
          { href: "#caps", label: "Safety Caps" },
          { href: "#engines", label: "Engines & Drift" },
        ]}
      />

      <SettingsSection />
    </div>
  );
}
