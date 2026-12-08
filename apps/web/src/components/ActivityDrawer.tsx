"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { ArrowRight, Bell, CheckCircle2, Coins, History, Loader2, RefreshCw, X } from "lucide-react";
import { websites, type ClientActivityItem } from "../lib/api";
import {
  getReceiptHistory,
  RECEIPT_RECORDED_EVENT,
  type PersistedReceiptEntry,
} from "./ActionReceipt";

interface ActivityDrawerProps {
  clientId: string | null;
  clientName?: string;
}

export default function ActivityDrawer({ clientId, clientName }: ActivityDrawerProps) {
  const [open, setOpen] = useState(false);
  const [unreadCount, setUnreadCount] = useState(0);
  const [localEntries, setLocalEntries] = useState<PersistedReceiptEntry[]>([]);
  const [serverItems, setServerItems] = useState<ClientActivityItem[]>([]);
  const [loading, setLoading] = useState(false);

  const loadLocal = useCallback(() => {
    setLocalEntries(getReceiptHistory(clientId));
  }, [clientId]);

  const loadServer = useCallback(async () => {
    if (!clientId) {
      setServerItems([]);
      return;
    }
    setLoading(true);
    try {
      const res = await websites.activity(clientId, 30);
      setServerItems(res.items);
    } catch {
      setServerItems([]);
    } finally {
      setLoading(false);
    }
  }, [clientId]);

  useEffect(() => {
    const onRecorded = () => {
      loadLocal();
      setUnreadCount((n) => n + 1);
    };
    window.addEventListener(RECEIPT_RECORDED_EVENT, onRecorded);
    return () => window.removeEventListener(RECEIPT_RECORDED_EVENT, onRecorded);
  }, [loadLocal]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  const handleOpen = () => {
    setOpen(true);
    setUnreadCount(0);
    loadLocal();
    void loadServer();
  };

  return (
    <>
      <button
        type="button"
        onClick={handleOpen}
        aria-label="Open activity history"
        className="relative inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-slate-200 text-xs font-medium text-slate-600 hover:bg-slate-100 hover:text-slate-900 transition"
      >
        <Bell className="w-3.5 h-3.5 text-slate-500" />
        <span className="hidden sm:inline">What happened</span>
        {unreadCount > 0 && (
          <span className="px-1.5 py-0.2 rounded-full bg-sky-600 text-white text-[10px] font-bold">
            {unreadCount}
          </span>
        )}
      </button>

      {open && (
        <div className="fixed inset-0 z-50 flex justify-end">
          <button
            type="button"
            aria-label="Close activity backdrop"
            onClick={() => setOpen(false)}
            className="fixed inset-0 bg-slate-950/40 backdrop-blur-xs"
          />
          <aside
            role="dialog"
            aria-modal="true"
            aria-label="Workspace activity receipts"
            className="relative z-10 w-full max-w-md bg-white border-l border-slate-200 shadow-2xl flex flex-col h-full"
          >
            <div className="px-5 py-4 border-b border-slate-200 flex items-center justify-between">
              <div>
                <div className="flex items-center gap-2">
                  <History className="w-4 h-4 text-sky-600" />
                  <h2 className="text-sm font-semibold text-slate-900">What happened</h2>
                </div>
                <p className="text-xs text-slate-500 mt-0.5">
                  Recent receipts &amp; persisted runs{clientName ? ` for ${clientName}` : ""}
                </p>
              </div>
              <div className="flex items-center gap-1">
                <button
                  type="button"
                  onClick={() => void loadServer()}
                  disabled={loading}
                  aria-label="Refresh activity"
                  className="p-1.5 rounded-lg text-slate-500 hover:text-slate-800 hover:bg-slate-100 transition disabled:opacity-50"
                >
                  <RefreshCw className={`w-4 h-4 ${loading ? "animate-spin" : ""}`} />
                </button>
                <button
                  type="button"
                  onClick={() => setOpen(false)}
                  aria-label="Close activity panel"
                  className="p-1.5 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100 transition"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>
            </div>

            <div className="flex-1 overflow-y-auto p-5 space-y-6">
              {localEntries.length > 0 && (
                <section className="space-y-2.5">
                  <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                    Your Recent Session Receipts ({localEntries.length})
                  </div>
                  <div className="space-y-2">
                    {localEntries.map((entry) => (
                      <div key={entry.id} className="border border-slate-200 rounded-xl p-3 bg-slate-50/70 space-y-1.5">
                        <div className="flex items-center justify-between gap-2">
                          <div className="flex items-center gap-1.5 min-w-0">
                            {entry.kind && (
                              <span className="px-1.5 py-0.2 rounded text-[9px] font-bold uppercase bg-sky-100 text-sky-800 border border-sky-200 shrink-0">
                                {entry.kind}
                              </span>
                            )}
                            <span className="text-xs font-semibold text-slate-900 truncate">{entry.title}</span>
                          </div>
                          <span className="text-[10px] font-mono text-slate-400 shrink-0">{entry.timestamp}</span>
                        </div>
                        <p className="text-xs text-slate-600">{entry.summary}</p>
                        {entry.primaryLink && (
                          <Link
                            href={entry.primaryLink.href}
                            onClick={() => setOpen(false)}
                            className="inline-flex items-center gap-1 text-[11px] font-medium text-sky-700 hover:underline"
                          >
                            {entry.primaryLink.label} <ArrowRight className="w-3 h-3" />
                          </Link>
                        )}
                      </div>
                    ))}
                  </div>
                </section>
              )}

              <section className="space-y-2.5">
                <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                  Persisted Server Activity ({serverItems.length})
                </div>
                {loading && serverItems.length === 0 ? (
                  <div className="py-8 flex items-center justify-center gap-2 text-xs text-slate-400">
                    <Loader2 className="w-4 h-4 animate-spin" />
                    <span>Loading audit trail &amp; job runs…</span>
                  </div>
                ) : serverItems.length === 0 ? (
                  <div className="text-xs text-slate-400 border border-dashed border-slate-200 rounded-xl p-6 text-center">
                    No persisted server actions yet for this website.
                  </div>
                ) : (
                  <div className="space-y-2">
                    {serverItems.map((item) => (
                      <div key={item.id} className="border border-slate-200 rounded-xl p-3 bg-white space-y-1.5">
                        <div className="flex items-center justify-between gap-2">
                          <div className="flex items-center gap-1.5 min-w-0">
                            <span className="px-1.5 py-0.2 rounded text-[9px] font-bold uppercase bg-slate-100 text-slate-700 border border-slate-200 shrink-0">
                              {item.kind}
                            </span>
                            <span className="text-xs font-semibold text-slate-900 truncate">{item.title}</span>
                          </div>
                          <span className="inline-flex items-center gap-1 text-[10px] text-emerald-700 font-medium shrink-0">
                            <CheckCircle2 className="w-3 h-3" />
                            {item.status}
                          </span>
                        </div>
                        <p className="text-xs text-slate-600 break-words">{item.summary}</p>
                        <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-400 pt-0.5">
                          <span>
                            {item.actor} · {item.at ? new Date(item.at).toLocaleString() : "—"}
                          </span>
                          {(item.cost_usd != null || item.tokens != null) && (
                            <span className="inline-flex items-center gap-1 font-mono text-slate-600">
                              <Coins className="w-3 h-3" />
                              {item.cost_usd != null ? `$${item.cost_usd.toFixed(4)}` : ""}
                              {item.tokens != null ? ` (${item.tokens} tok)` : ""}
                            </span>
                          )}
                        </div>
                        {item.href && (
                          <Link
                            href={item.href}
                            onClick={() => setOpen(false)}
                            className="inline-flex items-center gap-1 text-[11px] font-medium text-sky-700 hover:underline"
                          >
                            Open {item.source.replace("_", " ")} <ArrowRight className="w-3 h-3" />
                          </Link>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </section>
            </div>
          </aside>
        </div>
      )}
    </>
  );
}
