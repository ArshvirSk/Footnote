"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Coins,
  Info,
  Loader2,
  MinusCircle,
  RotateCcw,
  X,
  XCircle,
} from "lucide-react";
import { getSelectedClientId, getToken, type ActionKind } from "../lib/api";

export function makeReceiptId(prefix: string): string {
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
}

export interface ReceiptStep {
  label: string;
  status: "created" | "reused" | "skipped" | "failed" | "done" | string;
  detail: string;
  href?: string | null;
}

export interface ReceiptChange {
  label: string;
  before?: string;
  after?: string;
  created?: number;
  updated?: number;
  skipped?: number;
}

export interface ReceiptData {
  id?: string;
  clientId?: string;
  kind?: ActionKind;
  title: string;
  summary: string;
  tone?: "success" | "partial" | "info" | "error";
  timestamp?: string;
  metrics?: { label: string; value: string }[];
  changes?: ReceiptChange[];
  notChanged?: string[];
  costUsd?: number | null;
  tokensUsed?: number | null;
  progress?: { current?: number; total?: number; label: string } | null;
  nextStep?: string;
  steps?: ReceiptStep[];
  items?: string[];
  itemsTitle?: string;
  links?: { label: string; href: string }[];
  primaryLink?: { label: string; href: string };
  undo?: {
    label?: string;
    onUndo: () => Promise<void> | void;
  };
}

export interface PersistedReceiptEntry {
  id: string;
  clientId: string;
  kind?: ActionKind;
  title: string;
  summary: string;
  tone: "success" | "partial" | "info" | "error";
  timestamp: string;
  recordedAtIso: string;
  costUsd?: number | null;
  tokensUsed?: number | null;
  links?: { label: string; href: string }[];
  primaryLink?: { label: string; href: string };
}

const STORAGE_PREFIX = "footnote_receipt:";
const HISTORY_KEY_PREFIX = "footnote_receipt_history_v2:";
export const RECEIPT_RECORDED_EVENT = "footnote:receipt-recorded";

function getUserScopeKey(): string {
  const token = getToken();
  if (!token) return "anon";
  try {
    const parts = token.split(".");
    if (parts.length < 2) return "anon";
    const json = atob(parts[1].replace(/-/g, "+").replace(/_/g, "/"));
    const payload = JSON.parse(json) as { sub?: string; email?: string };
    return (payload.sub || payload.email || "anon").replace(/[^a-zA-Z0-9_-]/g, "_");
  } catch {
    return "anon";
  }
}

function historyStorageKey(clientId?: string | null): string {
  const cid = (clientId || "global").replace(/[^a-zA-Z0-9_-]/g, "_");
  return `${HISTORY_KEY_PREFIX}${getUserScopeKey()}:${cid}`;
}

export function recordReceiptHistory(receipt: ReceiptData, explicitClientId?: string | null): void {
  if (typeof window === "undefined") return;
  try {
    const cid = explicitClientId ?? receipt.clientId ?? getSelectedClientId() ?? "global";
    const key = historyStorageKey(cid);
    const ts = receipt.timestamp ?? new Date().toLocaleTimeString();
    const id = receipt.id ?? `${cid}:${receipt.title}:${ts}`;
    const raw = window.localStorage.getItem(key);
    const existing: PersistedReceiptEntry[] = raw ? (JSON.parse(raw) as PersistedReceiptEntry[]) : [];
    const dedupeKey = `${cid}|${receipt.title}|${receipt.summary}|${ts}`;
    if (existing.some((e) => `${e.clientId}|${e.title}|${e.summary}|${e.timestamp}` === dedupeKey)) {
      return;
    }
    const entry: PersistedReceiptEntry = {
      id,
      clientId: cid,
      kind: receipt.kind,
      title: receipt.title,
      summary: receipt.summary,
      tone: receipt.tone ?? "success",
      timestamp: ts,
      recordedAtIso: new Date().toISOString(),
      costUsd: receipt.costUsd ?? null,
      tokensUsed: receipt.tokensUsed ?? null,
      links: receipt.links,
      primaryLink: receipt.primaryLink,
    };
    const next = [entry, ...existing].slice(0, 60);
    window.localStorage.setItem(key, JSON.stringify(next));
    window.dispatchEvent(new CustomEvent(RECEIPT_RECORDED_EVENT, { detail: entry }));
  } catch {
    // ignore storage quota errors
  }
}

export function getReceiptHistory(clientId?: string | null): PersistedReceiptEntry[] {
  if (typeof window === "undefined") return [];
  try {
    const cid = clientId ?? getSelectedClientId() ?? "global";
    const raw = window.localStorage.getItem(historyStorageKey(cid));
    const all: PersistedReceiptEntry[] = raw ? (JSON.parse(raw) as PersistedReceiptEntry[]) : [];
    return all;
  } catch {
    return [];
  }
}

export function savePendingReceipt(scope: string, receipt: ReceiptData): void {
  if (typeof window === "undefined") return;
  const enriched = { ...receipt, timestamp: receipt.timestamp ?? new Date().toLocaleTimeString() };
  try {
    window.sessionStorage.setItem(`${STORAGE_PREFIX}${scope}`, JSON.stringify(enriched));
    recordReceiptHistory(enriched);
  } catch {
    // ignore storage quota errors
  }
}

export function consumePendingReceipt(scope: string): ReceiptData | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.sessionStorage.getItem(`${STORAGE_PREFIX}${scope}`);
    if (!raw) return null;
    window.sessionStorage.removeItem(`${STORAGE_PREFIX}${scope}`);
    return JSON.parse(raw) as ReceiptData;
  } catch {
    return null;
  }
}

export function buildAutoCalibrateReceipt(
  clientName: string,
  res: {
    client_id: string;
    homepage_reachable: boolean;
    homepage_url?: string | null;
    homepage_title?: string | null;
    profile_seeded: boolean;
    memory_chunks_created: number;
    personas_created: number;
    created_personas: string[];
    prompts_created: number;
    created_prompts_sample: string[];
    configured_engines: string[];
    audit_id: string | null;
    audit_score: number | null;
    audit_findings_count?: number | null;
    baseline_runs: number;
    steps: { step: string; status: string; detail: string; href?: string | null }[];
  },
): ReceiptData {
  const anySkipped = res.steps.some((s) => s.status === "skipped" || s.status === "failed");
  return {
    clientId: res.client_id,
    kind: "DO",
    title: `Auto-Calibration Receipt — ${clientName}`,
    summary:
      `Verified domain setup for ${clientName}` +
      (res.homepage_title ? ` ("${res.homepage_title}")` : "") +
      `. Inspect every step and output below.`,
    tone: anySkipped ? "partial" : "success",
    timestamp: new Date().toLocaleTimeString(),
    metrics: [
      { label: "Homepage", value: res.homepage_reachable ? "Reachable" : "Unreachable" },
      { label: "Profile", value: res.profile_seeded ? "Seeded" : "Preserved" },
      { label: "Personas", value: res.personas_created > 0 ? `+${res.personas_created} created` : "Kept existing" },
      { label: "Prompts", value: `+${res.prompts_created} created` },
      { label: "Audit Score", value: res.audit_score !== null ? `${Math.round(res.audit_score)}/100` : "Skipped" },
      { label: "Engines", value: res.configured_engines.join(", ") || "default" },
    ],
    steps: res.steps.map((s) => ({
      label: s.step,
      status: s.status,
      detail: s.detail,
      href: s.href,
    })),
    itemsTitle: res.created_prompts_sample.length > 0 ? "Sample prompts added" : undefined,
    items: res.created_prompts_sample.length > 0 ? res.created_prompts_sample : undefined,
    primaryLink: { label: "Inspect Prompts", href: "/ops/visibility#prompts" },
  };
}

export function buildAuditReceipt(
  title: string,
  detail: {
    id: string;
    score: number | null;
    findings: { severity: string; rule: string }[];
    pages: unknown[];
    summary: Record<string, unknown>;
  },
): ReceiptData {
  const speed = (detail.summary.speed ?? {}) as Record<string, unknown>;
  const speedVal =
    typeof speed.performance_score === "number"
      ? `${speed.performance_score}/100`
      : String(speed.status ?? "not_configured");
  return {
    kind: "DO",
    title,
    summary: `Crawled ${String(detail.summary.host ?? "site")} (${detail.pages.length} page(s), ${detail.findings.length} finding(s)).`,
    tone: detail.findings.some((f) => f.severity === "critical" || f.severity === "high") ? "partial" : "success",
    timestamp: new Date().toLocaleTimeString(),
    metrics: [
      { label: "AEO Score", value: detail.score !== null ? `${Math.round(detail.score)}/100` : "—" },
      { label: "Pages Crawled", value: String(detail.summary.pages_crawled ?? detail.pages.length) },
      { label: "Sitemap URLs", value: String(detail.summary.sitemap_urls ?? 0) },
      { label: "Open Findings", value: String(detail.findings.length) },
      { label: "PageSpeed", value: speedVal },
    ],
    itemsTitle: detail.findings.length > 0 ? "Top findings detected" : undefined,
    items: detail.findings.slice(0, 5).map((f) => `[${f.severity.toUpperCase()}] ${f.rule.replace(/_/g, " ")}`),
    primaryLink: { label: "View in Fix", href: "/ops/fix#crawl" },
  };
}

function stepBadge(status: string): { cls: string; icon: React.ReactNode; label: string } {
  switch (status) {
    case "created":
    case "done":
      return {
        cls: "bg-emerald-50 text-emerald-700 border-emerald-200",
        icon: <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600 shrink-0" />,
        label: status,
      };
    case "reused":
      return {
        cls: "bg-sky-50 text-sky-700 border-sky-200",
        icon: <Info className="w-3.5 h-3.5 text-sky-600 shrink-0" />,
        label: "kept",
      };
    case "failed":
      return {
        cls: "bg-rose-50 text-rose-700 border-rose-200",
        icon: <AlertTriangle className="w-3.5 h-3.5 text-rose-600 shrink-0" />,
        label: "failed",
      };
    default:
      return {
        cls: "bg-amber-50 text-amber-800 border-amber-200",
        icon: <MinusCircle className="w-3.5 h-3.5 text-amber-600 shrink-0" />,
        label: status,
      };
  }
}

function kindBadgeClass(kind: ActionKind): string {
  switch (kind) {
    case "DO":
      return "bg-sky-100 text-sky-800 border-sky-200";
    case "DRAFT":
      return "bg-violet-100 text-violet-800 border-violet-200";
    case "MARK":
      return "bg-slate-100 text-slate-700 border-slate-200";
  }
}

export default function ActionReceipt({
  receipt,
  onClose,
}: {
  receipt: ReceiptData | null;
  onClose: () => void;
}) {
  const [undoBusy, setUndoBusy] = useState(false);

  useEffect(() => {
    if (receipt) {
      recordReceiptHistory(receipt);
    }
  }, [receipt]);

  if (!receipt) return null;

  const tone = receipt.tone ?? "success";
  const borderCls =
    tone === "error"
      ? "border-rose-200 border-l-4 border-l-rose-500"
      : tone === "partial"
        ? "border-amber-200 border-l-4 border-l-amber-500"
        : tone === "info"
          ? "border-sky-200 border-l-4 border-l-sky-500"
          : "border-emerald-200 border-l-4 border-l-emerald-500";

  const progressPct =
    receipt.progress?.total && receipt.progress.total > 0
      ? Math.min(100, Math.round(((receipt.progress.current ?? 0) / receipt.progress.total) * 100))
      : null;

  return (
    <div
      role="status"
      aria-live="polite"
      className={`bg-white border ${borderCls} rounded-xl shadow-xs p-5 space-y-4`}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            {tone === "error" ? (
              <XCircle className="w-4 h-4 text-rose-600 shrink-0" />
            ) : tone === "partial" ? (
              <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0" />
            ) : tone === "info" ? (
              <Info className="w-4 h-4 text-sky-600 shrink-0" />
            ) : (
              <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
            )}
            {receipt.kind && (
              <span className={`px-1.5 py-0.5 rounded text-[10px] font-bold border ${kindBadgeClass(receipt.kind)}`}>
                {receipt.kind}
              </span>
            )}
            <h3 className="text-sm font-semibold text-slate-900">{receipt.title}</h3>
            {receipt.timestamp && (
              <span className="text-[11px] font-mono text-slate-400">{receipt.timestamp}</span>
            )}
            {(receipt.costUsd != null || receipt.tokensUsed != null) && (
              <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-slate-100 text-slate-700 text-[11px] font-mono">
                <Coins className="w-3 h-3 text-slate-500" />
                {receipt.costUsd != null ? `$${receipt.costUsd.toFixed(4)}` : ""}
                {receipt.tokensUsed != null ? ` · ${receipt.tokensUsed.toLocaleString()} tok` : ""}
              </span>
            )}
          </div>
          <p className="text-xs sm:text-sm text-slate-600">{receipt.summary}</p>
          {receipt.nextStep && (
            <p className="text-xs text-slate-700 bg-slate-50 border border-slate-200 rounded-lg px-2.5 py-1.5 mt-1">
              <strong className="font-semibold">Next step:</strong> {receipt.nextStep}
            </p>
          )}
        </div>

        <div className="flex items-center gap-2 shrink-0 flex-wrap justify-end">
          {receipt.undo && (
            <button
              type="button"
              disabled={undoBusy}
              onClick={async () => {
                setUndoBusy(true);
                try {
                  await receipt.undo?.onUndo();
                } finally {
                  setUndoBusy(false);
                }
              }}
              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-slate-300 bg-white hover:bg-slate-50 text-slate-700 text-xs font-medium transition disabled:opacity-50"
            >
              {undoBusy ? <Loader2 className="w-3 h-3 animate-spin" /> : <RotateCcw className="w-3 h-3" />}
              {receipt.undo.label ?? "Undo"}
            </button>
          )}
          {receipt.primaryLink && (
            <Link
              href={receipt.primaryLink.href}
              className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 text-white text-xs font-medium transition"
            >
              {receipt.primaryLink.label}
              <ArrowRight className="w-3 h-3" />
            </Link>
          )}
          <button
            type="button"
            onClick={onClose}
            aria-label="Dismiss execution receipt"
            className="p-1.5 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100 transition"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
      </div>

      {receipt.progress && (
        <div className="bg-sky-50/70 border border-sky-200 rounded-lg p-3 space-y-1.5">
          <div className="flex items-center justify-between text-xs text-sky-900 font-medium">
            <span className="inline-flex items-center gap-1.5">
              <Loader2 className="w-3.5 h-3.5 animate-spin text-sky-600" />
              {receipt.progress.label}
            </span>
            {progressPct !== null && (
              <span className="font-mono text-[11px]">
                {receipt.progress.current ?? 0}/{receipt.progress.total} ({progressPct}%)
              </span>
            )}
          </div>
          {progressPct !== null && (
            <div className="h-1.5 w-full bg-sky-100 rounded-full overflow-hidden">
              <div className="h-full bg-sky-600 transition-all" style={{ width: `${progressPct}%` }} />
            </div>
          )}
        </div>
      )}

      {receipt.metrics && receipt.metrics.length > 0 && (
        <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-6 gap-2.5">
          {receipt.metrics.map((m) => (
            <div key={m.label} className="bg-slate-50 border border-slate-200/80 rounded-lg px-3 py-2">
              <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">{m.label}</div>
              <div className="text-xs sm:text-sm font-semibold text-slate-900 mt-0.5 truncate" title={m.value}>
                {m.value}
              </div>
            </div>
          ))}
        </div>
      )}

      {receipt.changes && receipt.changes.length > 0 && (
        <div className="border border-slate-200/80 rounded-lg overflow-hidden">
          <div className="px-3.5 py-2 bg-slate-50 border-b border-slate-100 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
            What changed
          </div>
          <div className="divide-y divide-slate-100 text-xs">
            {receipt.changes.map((c) => (
              <div key={c.label} className="px-3.5 py-2 flex flex-wrap items-center justify-between gap-2 bg-white">
                <span className="font-medium text-slate-800">{c.label}</span>
                <div className="flex flex-wrap items-center gap-2 font-mono text-[11px]">
                  {c.before !== undefined && c.after !== undefined && (
                    <span className="text-slate-600">
                      <span className="text-slate-400 line-through mr-1">{c.before}</span>
                      &rarr; <span className="text-emerald-700 font-semibold">{c.after}</span>
                    </span>
                  )}
                  {c.created !== undefined && <span className="text-emerald-700">+{c.created} created</span>}
                  {c.updated !== undefined && <span className="text-sky-700">{c.updated} updated</span>}
                  {c.skipped !== undefined && <span className="text-slate-500">{c.skipped} skipped</span>}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {receipt.steps && receipt.steps.length > 0 && (
        <div className="divide-y divide-slate-100 border border-slate-200/80 rounded-lg overflow-hidden">
          {receipt.steps.map((s) => {
            const b = stepBadge(s.status);
            return (
              <div key={s.label} className="px-3.5 py-2.5 flex items-start justify-between gap-3 bg-white text-xs">
                <div className="flex items-start gap-2.5 min-w-0">
                  <div className="mt-0.5">{b.icon}</div>
                  <div className="min-w-0">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="font-semibold text-slate-800">{s.label}</span>
                      <span className={`px-1.5 py-0.2 rounded border text-[10px] font-semibold uppercase ${b.cls}`}>
                        {b.label}
                      </span>
                    </div>
                    <div className="text-slate-600 mt-0.5 break-words">{s.detail}</div>
                  </div>
                </div>
                {s.href && (
                  <Link href={s.href} className="text-sky-700 hover:underline font-medium shrink-0 mt-0.5">
                    Inspect &rarr;
                  </Link>
                )}
              </div>
            );
          })}
        </div>
      )}

      {receipt.notChanged && receipt.notChanged.length > 0 && (
        <div className="bg-slate-50 border border-slate-200/80 rounded-lg px-3.5 py-2.5 text-xs text-slate-600 space-y-1">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
            What did not change (and why)
          </div>
          <ul className="space-y-0.5">
            {receipt.notChanged.map((item) => (
              <li key={item}>• {item}</li>
            ))}
          </ul>
        </div>
      )}

      {receipt.items && receipt.items.length > 0 && (
        <div className="bg-slate-50 border border-slate-200/80 rounded-lg px-3.5 py-2.5">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 mb-1.5">
            {receipt.itemsTitle ?? "Sample records affected"}
          </div>
          <ul className="space-y-1 text-xs text-slate-700">
            {receipt.items.map((item) => (
              <li key={item} className="truncate">
                • {item}
              </li>
            ))}
          </ul>
        </div>
      )}

      {receipt.links && receipt.links.length > 0 && (
        <div className="flex flex-wrap gap-2 pt-1">
          {receipt.links.map((lk) => (
            <Link
              key={`${lk.href}-${lk.label}`}
              href={lk.href}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-100 hover:bg-slate-200 text-slate-700 text-xs font-medium transition"
            >
              {lk.label}
              <ArrowRight className="w-3 h-3" />
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}
