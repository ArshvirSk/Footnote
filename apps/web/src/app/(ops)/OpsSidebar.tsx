"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  BarChart3,
  BookOpen,
  ExternalLink,
  Eye,
  Globe,
  Kanban,
  LayoutDashboard,
  Settings2,
  ShieldAlert,
  type LucideIcon,
} from "lucide-react";

interface NavItem {
  href: string;
  label: string;
  icon: LucideIcon;
  matchPrefixes: string[];
}

export const OPS_PRIMARY_NAV: NavItem[] = [
  {
    href: "/ops",
    label: "Today",
    icon: LayoutDashboard,
    matchPrefixes: ["/ops"],
  },
  {
    href: "/ops/visibility",
    label: "Visibility",
    icon: Eye,
    matchPrefixes: ["/ops/visibility", "/ops/prompts"],
  },
  {
    href: "/ops/fix",
    label: "Fix",
    icon: ShieldAlert,
    matchPrefixes: ["/ops/fix"],
  },
  {
    href: "/ops/content",
    label: "Content",
    icon: Kanban,
    matchPrefixes: ["/ops/content"],
  },
  {
    href: "/ops/results",
    label: "Results",
    icon: BarChart3,
    matchPrefixes: ["/ops/results"],
  },
];

export const OPS_UTILITY_NAV: NavItem[] = [
  {
    href: "/ops/websites",
    label: "Websites",
    icon: Globe,
    matchPrefixes: ["/ops/websites"],
  },
  {
    href: "/ops/settings",
    label: "Settings",
    icon: Settings2,
    matchPrefixes: ["/ops/settings"],
  },
];

function isActive(pathname: string, item: NavItem): boolean {
  if (item.href === "/ops") return pathname === "/ops";
  return item.matchPrefixes.some((p) => pathname === p || pathname.startsWith(`${p}/`));
}

export function OpsNavList({ onNavigate }: { onNavigate?: () => void }) {
  const pathname = usePathname();

  return (
    <div className="flex-1 flex flex-col justify-between overflow-y-auto px-3 py-4 space-y-6">
      <nav className="space-y-1.5 text-sm" aria-label="Ops primary navigation">
        <div className="px-3 pb-1.5 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
          Workflow
        </div>
        {OPS_PRIMARY_NAV.map((item) => {
          const active = isActive(pathname, item);
          const Icon = item.icon;
          return (
            <Link
              key={item.href}
              href={item.href}
              onClick={onNavigate}
              aria-current={active ? "page" : undefined}
              className={`flex items-center gap-2.5 px-3 py-2.5 rounded-lg transition-colors ${
                active
                  ? "bg-slate-900 text-white font-medium border-l-2 border-sky-400"
                  : "text-slate-400 hover:bg-slate-900/60 hover:text-slate-100 border-l-2 border-transparent"
              }`}
            >
              <Icon className={`w-4 h-4 shrink-0 ${active ? "text-sky-400" : "text-slate-500"}`} />
              <span>{item.label}</span>
            </Link>
          );
        })}
      </nav>

      <div className="pt-4 border-t border-slate-800/80 space-y-1 text-xs">
        <div className="px-3 pb-1 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
          Workspace
        </div>
        {OPS_UTILITY_NAV.map((item) => {
          const active = isActive(pathname, item);
          const Icon = item.icon;
          return (
            <Link
              key={item.href}
              href={item.href}
              onClick={onNavigate}
              aria-current={active ? "page" : undefined}
              className={`flex items-center gap-2.5 px-3 py-2 rounded-lg transition-colors ${
                active
                  ? "bg-slate-900 text-white font-medium border-l-2 border-sky-400"
                  : "text-slate-400 hover:bg-slate-900/60 hover:text-slate-100 border-l-2 border-transparent"
              }`}
            >
              <Icon className={`w-3.5 h-3.5 shrink-0 ${active ? "text-sky-400" : "text-slate-500"}`} />
              <span>{item.label}</span>
            </Link>
          );
        })}
        <Link
          href="/portal"
          onClick={onNavigate}
          className="flex items-center justify-between px-3 py-2 rounded-lg text-slate-400 hover:bg-slate-900/60 hover:text-slate-100 transition"
        >
          <span>Preview as client</span>
          <ExternalLink className="w-3.5 h-3.5 text-slate-500" />
        </Link>
        <Link
          href="/methodology"
          onClick={onNavigate}
          className="flex items-center justify-between px-3 py-2 rounded-lg text-slate-400 hover:bg-slate-900/60 hover:text-slate-100 transition"
        >
          <span>Methodology (?)</span>
          <BookOpen className="w-3.5 h-3.5 text-slate-500" />
        </Link>
      </div>
    </div>
  );
}

export default function OpsSidebar() {
  return (
    <aside className="hidden md:flex md:sticky md:top-0 md:h-screen w-64 bg-slate-950 text-slate-100 flex-shrink-0 flex-col border-r border-slate-800">
      <Link
        href="/"
        className="h-16 flex items-center gap-2.5 px-5 font-bold text-base border-b border-slate-800 hover:bg-slate-900/50 transition"
      >
        <span className="w-7 h-7 rounded-lg bg-slate-900 border border-sky-500/40 flex items-center justify-center text-sky-400 font-black text-xs">
          F
        </span>
        <span className="tracking-tight text-white">Footnote</span>
        <span className="ml-auto text-[10px] font-semibold uppercase tracking-wider px-2 py-0.5 rounded-full bg-slate-800 text-slate-400 border border-slate-700">
          Ops
        </span>
      </Link>
      <OpsNavList />
    </aside>
  );
}
