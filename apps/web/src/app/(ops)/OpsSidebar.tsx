"use client";

import { useSyncExternalStore } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { BrandEmblem } from "@/components/BrandMark";
import {
  BarChart3,
  BookOpen,
  ExternalLink,
  Eye,
  Globe,
  Kanban,
  LayoutDashboard,
  PanelLeftClose,
  PanelLeftOpen,
  Settings2,
  ShieldAlert,
  type LucideIcon,
} from "lucide-react";

const SIDEBAR_STORAGE_KEY = "footnote_ops_sidebar_collapsed";
const SIDEBAR_EVENT = "footnote:sidebar-changed";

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

function subscribeSidebar(cb: () => void): () => void {
  if (typeof window === "undefined") return () => {};
  const handler = () => cb();
  window.addEventListener("storage", handler);
  window.addEventListener(SIDEBAR_EVENT, handler);
  return () => {
    window.removeEventListener("storage", handler);
    window.removeEventListener(SIDEBAR_EVENT, handler);
  };
}

function getSidebarSnapshot(): boolean {
  if (typeof window === "undefined") return false;
  try {
    return window.localStorage.getItem(SIDEBAR_STORAGE_KEY) === "1";
  } catch {
    return false;
  }
}

export function OpsNavList({
  onNavigate,
  collapsed = false,
  onToggleCollapse,
}: {
  onNavigate?: () => void;
  collapsed?: boolean;
  onToggleCollapse?: () => void;
}) {
  const pathname = usePathname();

  return (
    <div className="flex-1 flex flex-col justify-between overflow-y-auto px-2.5 py-4 space-y-6">
      <nav className="space-y-1.5 text-sm" aria-label="Ops primary navigation">
        {!collapsed && (
          <div className="px-3 pb-1.5 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
            Workflow
          </div>
        )}
        {OPS_PRIMARY_NAV.map((item) => {
          const active = isActive(pathname, item);
          const Icon = item.icon;
          return (
            <Link
              key={item.href}
              href={item.href}
              onClick={onNavigate}
              title={collapsed ? item.label : undefined}
              aria-label={item.label}
              aria-current={active ? "page" : undefined}
              className={`flex items-center ${
                collapsed ? "justify-center px-0 py-2.5" : "gap-2.5 px-3 py-2.5"
              } rounded-lg transition-colors ${
                active
                  ? "bg-slate-900 text-white font-medium border-l-2 border-sky-400"
                  : "text-slate-400 hover:bg-slate-900/60 hover:text-slate-100 border-l-2 border-transparent"
              }`}
            >
              <Icon className={`w-4 h-4 shrink-0 ${active ? "text-sky-400" : "text-slate-500"}`} />
              {!collapsed && <span>{item.label}</span>}
            </Link>
          );
        })}
      </nav>

      <div className="pt-4 border-t border-slate-800/80 space-y-1 text-xs">
        {!collapsed && (
          <div className="px-3 pb-1 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
            Workspace
          </div>
        )}
        {OPS_UTILITY_NAV.map((item) => {
          const active = isActive(pathname, item);
          const Icon = item.icon;
          return (
            <Link
              key={item.href}
              href={item.href}
              onClick={onNavigate}
              title={collapsed ? item.label : undefined}
              aria-label={item.label}
              aria-current={active ? "page" : undefined}
              className={`flex items-center ${
                collapsed ? "justify-center px-0 py-2" : "gap-2.5 px-3 py-2"
              } rounded-lg transition-colors ${
                active
                  ? "bg-slate-900 text-white font-medium border-l-2 border-sky-400"
                  : "text-slate-400 hover:bg-slate-900/60 hover:text-slate-100 border-l-2 border-transparent"
              }`}
            >
              <Icon className={`w-3.5 h-3.5 shrink-0 ${active ? "text-sky-400" : "text-slate-500"}`} />
              {!collapsed && <span>{item.label}</span>}
            </Link>
          );
        })}
        <Link
          href="/portal"
          onClick={onNavigate}
          title={collapsed ? "Preview as client" : undefined}
          aria-label="Preview as client"
          className={`flex items-center ${
            collapsed ? "justify-center px-0 py-2" : "justify-between px-3 py-2"
          } rounded-lg text-slate-400 hover:bg-slate-900/60 hover:text-slate-100 transition`}
        >
          {!collapsed && <span>Preview as client</span>}
          <ExternalLink className="w-3.5 h-3.5 text-slate-500 shrink-0" />
        </Link>
        <Link
          href="/methodology"
          onClick={onNavigate}
          title={collapsed ? "Methodology" : undefined}
          aria-label="Methodology"
          className={`flex items-center ${
            collapsed ? "justify-center px-0 py-2" : "justify-between px-3 py-2"
          } rounded-lg text-slate-400 hover:bg-slate-900/60 hover:text-slate-100 transition`}
        >
          {!collapsed && <span>Methodology (?)</span>}
          <BookOpen className="w-3.5 h-3.5 text-slate-500 shrink-0" />
        </Link>

        {onToggleCollapse && (
          <button
            type="button"
            onClick={onToggleCollapse}
            title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            className={`w-full mt-2 pt-2 border-t border-slate-800/80 flex items-center ${
              collapsed ? "justify-center px-0 py-2" : "justify-between px-3 py-2"
            } rounded-lg text-slate-400 hover:bg-slate-900/60 hover:text-slate-100 transition cursor-pointer`}
          >
            {!collapsed && <span>Collapse sidebar</span>}
            {collapsed ? (
              <PanelLeftOpen className="w-3.5 h-3.5 text-slate-400 shrink-0" />
            ) : (
              <PanelLeftClose className="w-3.5 h-3.5 text-slate-500 shrink-0" />
            )}
          </button>
        )}
      </div>
    </div>
  );
}

export default function OpsSidebar() {
  const collapsed = useSyncExternalStore(subscribeSidebar, getSidebarSnapshot, () => false);

  const toggle = () => {
    try {
      window.localStorage.setItem(SIDEBAR_STORAGE_KEY, collapsed ? "0" : "1");
      window.dispatchEvent(new Event(SIDEBAR_EVENT));
    } catch {
      // ignore storage quota errors
    }
  };

  return (
    <aside
      className={`hidden md:flex md:sticky md:top-0 md:h-screen ${
        collapsed ? "w-[68px]" : "w-64"
      } bg-slate-950 text-slate-100 flex-shrink-0 flex-col border-r border-slate-800 transition-all duration-150`}
    >
      <Link
        href="/"
        title="Footnote Ops"
        className={`h-16 flex items-center ${
          collapsed ? "justify-center px-0" : "gap-2.5 px-5"
        } font-bold text-base border-b border-slate-800 hover:bg-slate-900/50 transition`}
      >
        <BrandEmblem size={28} />
        {!collapsed && (
          <>
            <span className="tracking-tight text-white">Footnote</span>
            <span className="ml-auto text-[10px] font-semibold uppercase tracking-wider px-2 py-0.5 rounded-full bg-slate-800 text-slate-400 border border-slate-700">
              Ops
            </span>
          </>
        )}
      </Link>
      <OpsNavList collapsed={collapsed} onToggleCollapse={toggle} />
    </aside>
  );
}
