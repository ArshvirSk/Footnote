"use client";

import { useEffect, useRef } from "react";
import { AlertTriangle, CheckCircle2, Clock, Coins, ExternalLink, Loader2, ShieldCheck, Undo2, X } from "lucide-react";
import type { ActionKind, ActionPreviewPayload } from "../lib/api";

export interface PreviewOptionToggle {
  label: string;
  description?: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
}

interface ActionPreviewProps {
  open: boolean;
  preview: ActionPreviewPayload | null;
  loadingPreview?: boolean;
  executing?: boolean;
  error?: string | null;
  confirmLabel?: string;
  optionToggle?: PreviewOptionToggle;
  onConfirm: () => Promise<void> | void;
  onCancel: () => void;
}

function kindBadge(kind: ActionKind): string {
  switch (kind) {
    case "DO":
      return "bg-sky-100 text-sky-800 border-sky-200";
    case "DRAFT":
      return "bg-violet-100 text-violet-800 border-violet-200";
    case "MARK":
      return "bg-slate-100 text-slate-700 border-slate-200";
  }
}

export default function ActionPreview({
  open,
  preview,
  loadingPreview = false,
  executing = false,
  error = null,
  confirmLabel,
  optionToggle,
  onConfirm,
  onCancel,
}: ActionPreviewProps) {
  const confirmRef = useRef<HTMLButtonElement | null>(null);

  useEffect(() => {
    if (!open) return;
    const prevFocus = document.activeElement as HTMLElement | null;
    const t = window.setTimeout(() => confirmRef.current?.focus(), 10);
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !executing) {
        onCancel();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => {
      window.clearTimeout(t);
      window.removeEventListener("keydown", onKey);
      prevFocus?.focus?.();
    };
  }, [open, executing, onCancel]);

  if (!open) return null;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="action-preview-title"
      className="fixed inset-0 z-50 bg-slate-950/50 backdrop-blur-xs flex items-center justify-center p-4"
    >
      <div className="bg-white border border-slate-200 rounded-2xl max-w-2xl w-full shadow-2xl overflow-hidden max-h-[90vh] flex flex-col">
        <div className="px-6 py-4 border-b border-slate-100 flex items-start justify-between gap-4">
          <div className="space-y-1">
            <div className="flex items-center gap-2">
              {preview && (
                <span className={`px-2 py-0.5 rounded text-[10px] font-bold uppercase border ${kindBadge(preview.kind)}`}>
                  {preview.kind}
                </span>
              )}
              <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                Action Preview
              </span>
            </div>
            <h2 id="action-preview-title" className="text-lg font-semibold text-slate-900">
              {preview?.title ?? "Calculating live preview…"}
            </h2>
          </div>
          <button
            type="button"
            onClick={onCancel}
            disabled={executing}
            aria-label="Close action preview"
            className="p-1.5 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100 transition disabled:opacity-50"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <div className="p-6 overflow-y-auto space-y-5 text-sm">
          {loadingPreview && !preview ? (
            <div className="py-10 flex flex-col items-center justify-center gap-2 text-slate-500 text-xs">
              <Loader2 className="w-6 h-6 animate-spin text-sky-600" />
              <span>Computing exact counts and side effects from current workspace state…</span>
            </div>
          ) : preview ? (
            <>
              <p className="text-slate-600 leading-relaxed">{preview.summary}</p>

              {(preview.warnings?.length ?? 0) > 0 && (
                <div className="bg-amber-50 border border-amber-200 rounded-xl p-3.5 space-y-1 text-xs text-amber-900">
                  {(preview.warnings ?? []).map((w) => (
                    <div key={w} className="flex items-start gap-2">
                      <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0 mt-0.5" />
                      <span>{w}</span>
                    </div>
                  ))}
                </div>
              )}

              {(preview.unavailable_engines?.length ?? 0) > 0 && (
                <div className="bg-slate-50 border border-slate-200 rounded-xl p-3.5 space-y-1.5 text-xs text-slate-700">
                  <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                    Will not run (missing key / no credits)
                  </div>
                  <ul className="space-y-1 font-mono text-[11px]">
                    {(preview.unavailable_engines ?? []).map((item) => (
                      <li key={item}>• {item}</li>
                    ))}
                  </ul>
                </div>
              )}

              {optionToggle && (
                <label className="flex items-start gap-3 p-3.5 rounded-xl border border-sky-200 bg-sky-50/50 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={optionToggle.checked}
                    onChange={(e) => optionToggle.onChange(e.target.checked)}
                    className="mt-0.5 h-4 w-4 rounded border-slate-300 text-slate-900"
                  />
                  <div>
                    <div className="text-xs font-semibold text-slate-900">{optionToggle.label}</div>
                    {optionToggle.description && (
                      <div className="text-xs text-slate-600 mt-0.5">{optionToggle.description}</div>
                    )}
                  </div>
                </label>
              )}

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div className="border border-slate-200 rounded-xl p-4 bg-slate-50/50 space-y-2">
                  <div className="text-xs font-semibold uppercase tracking-wider text-slate-700 flex items-center gap-1.5">
                    <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />
                    What will happen
                  </div>
                  <ul className="space-y-1.5 text-xs text-slate-700">
                    {preview.what_will_happen.map((line) => (
                      <li key={line}>• {line}</li>
                    ))}
                  </ul>
                </div>

                <div className="border border-slate-200 rounded-xl p-4 bg-slate-50/50 space-y-2">
                  <div className="text-xs font-semibold uppercase tracking-wider text-slate-700 flex items-center gap-1.5">
                    <ShieldCheck className="w-3.5 h-3.5 text-slate-500" />
                    What will NOT change
                  </div>
                  <ul className="space-y-1.5 text-xs text-slate-600">
                    {preview.what_will_not_change.map((line) => (
                      <li key={line}>• {line}</li>
                    ))}
                  </ul>
                </div>
              </div>

              {Object.keys(preview.counts).length > 0 && (
                <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5">
                  {Object.entries(preview.counts).map(([k, v]) => (
                    <div key={k} className="border border-slate-200 rounded-lg px-3 py-2 bg-white">
                      <div className="text-[10px] uppercase tracking-wider text-slate-400 font-semibold">
                        {k.replace(/_/g, " ")}
                      </div>
                      <div className="text-xs font-semibold text-slate-900 mt-0.5 truncate" title={String(v)}>
                        {String(v)}
                      </div>
                    </div>
                  ))}
                </div>
              )}

              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 text-xs">
                <div className="bg-slate-50 border border-slate-200 rounded-lg p-2.5">
                  <div className="text-[10px] uppercase text-slate-400 font-semibold">API Calls</div>
                  <div className="font-mono font-semibold text-slate-900 mt-0.5">{preview.estimated_api_calls}</div>
                </div>
                <div className="bg-slate-50 border border-slate-200 rounded-lg p-2.5">
                  <div className="text-[10px] uppercase text-slate-400 font-semibold flex items-center gap-1">
                    <Coins className="w-3 h-3" /> Cost (estimate)
                  </div>
                  <div className="font-mono font-semibold text-slate-900 mt-0.5">
                    ${preview.estimated_cost_usd.toFixed(3)}
                  </div>
                </div>
                <div className="bg-slate-50 border border-slate-200 rounded-lg p-2.5">
                  <div className="text-[10px] uppercase text-slate-400 font-semibold flex items-center gap-1">
                    <Clock className="w-3 h-3" /> Est. Time
                  </div>
                  <div className="font-mono font-semibold text-slate-900 mt-0.5">~{preview.estimated_seconds}s</div>
                </div>
                <div className="bg-slate-50 border border-slate-200 rounded-lg p-2.5">
                  <div className="text-[10px] uppercase text-slate-400 font-semibold flex items-center gap-1">
                    <ExternalLink className="w-3 h-3" /> Publishes?
                  </div>
                  <div className={`font-semibold mt-0.5 ${preview.publishes_externally ? "text-amber-700" : "text-slate-800"}`}>
                    {preview.publishes_externally ? "Yes (External)" : "No (Internal)"}
                  </div>
                </div>
              </div>

              <div className="flex items-start gap-2 text-xs text-slate-600 bg-slate-50 border border-slate-200 rounded-lg px-3 py-2">
                <Undo2 className="w-3.5 h-3.5 text-slate-500 shrink-0 mt-0.5" />
                <span>
                  <strong className="font-semibold text-slate-800">
                    {preview.reversible ? "Reversible:" : "Irreversible:"}
                  </strong>{" "}
                  {preview.reversibility_note || (preview.reversible ? "Can be undone later." : "Cannot be undone.")}
                </span>
              </div>
            </>
          ) : null}

          {error && (
            <div className="bg-rose-50 border border-rose-200 rounded-xl p-3 text-xs text-rose-800">
              {error}
            </div>
          )}
        </div>

        <div className="px-6 py-4 border-t border-slate-100 bg-slate-50/70 flex items-center justify-end gap-2.5">
          <button
            type="button"
            onClick={onCancel}
            disabled={executing}
            className="px-4 py-2 rounded-xl border border-slate-200 bg-white hover:bg-slate-50 text-slate-700 text-xs font-semibold transition disabled:opacity-50"
          >
            Cancel
          </button>
          <button
            ref={confirmRef}
            type="button"
            onClick={() => void onConfirm()}
            disabled={executing || loadingPreview}
            className={`inline-flex items-center gap-1.5 px-4 py-2 rounded-xl text-xs font-semibold text-white transition disabled:opacity-50 ${
              preview && !preview.reversible && preview.action_key.includes("prune")
                ? "bg-rose-600 hover:bg-rose-700"
                : "bg-slate-900 hover:bg-slate-800"
            }`}
          >
            {executing && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
            {executing ? "Running…" : (confirmLabel ?? "Confirm & Run")}
          </button>
        </div>
      </div>
    </div>
  );
}
