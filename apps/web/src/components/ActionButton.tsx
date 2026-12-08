"use client";

import { useEffect, useRef, useState } from "react";
import { HelpCircle, Loader2 } from "lucide-react";
import type { ActionKind, ActionPreviewPayload } from "../lib/api";
import ActionPreview, { type PreviewOptionToggle } from "./ActionPreview";

export interface ActionButtonProps {
  label: string;
  kind: ActionKind;
  whatThisDoes?: string;
  onPreview?: () => Promise<ActionPreviewPayload> | ActionPreviewPayload;
  onRun: () => Promise<void> | void;
  onError?: (message: string) => void;
  optionToggle?: PreviewOptionToggle;
  confirmLabel?: string;
  disabled?: boolean;
  busy?: boolean;
  variant?: "primary" | "secondary" | "soft" | "danger" | "subtle";
  size?: "xs" | "sm";
  icon?: React.ReactNode;
  className?: string;
  showKindBadge?: boolean;
  title?: string;
}

const VARIANT_CLASSES: Record<NonNullable<ActionButtonProps["variant"]>, string> = {
  primary: "bg-slate-900 hover:bg-slate-800 text-white border border-slate-900 shadow-xs",
  secondary: "bg-white hover:bg-slate-50 text-slate-700 border border-slate-200 shadow-2xs",
  soft: "bg-sky-50 hover:bg-sky-100 text-sky-800 border border-sky-200",
  danger: "bg-rose-50 hover:bg-rose-100 text-rose-700 border border-rose-200",
  subtle: "bg-slate-100 hover:bg-slate-200 text-slate-700 border border-slate-200",
};

const KIND_BADGE_CLASSES: Record<ActionKind, string> = {
  DO: "bg-sky-500/15 text-sky-700 border-sky-400/30",
  DRAFT: "bg-violet-500/15 text-violet-700 border-violet-400/30",
  MARK: "bg-slate-500/15 text-slate-600 border-slate-400/30",
};

const KIND_BADGE_ON_PRIMARY: Record<ActionKind, string> = {
  DO: "bg-sky-400/20 text-sky-200 border-sky-300/30",
  DRAFT: "bg-violet-400/20 text-violet-200 border-violet-300/30",
  MARK: "bg-white/15 text-slate-200 border-white/25",
};

export default function ActionButton({
  label,
  kind,
  whatThisDoes,
  onPreview,
  onRun,
  onError,
  optionToggle,
  confirmLabel,
  disabled = false,
  busy = false,
  variant = "secondary",
  size = "sm",
  icon,
  className = "",
  showKindBadge = true,
  title,
}: ActionButtonProps) {
  const [popoverOpen, setPopoverOpen] = useState(false);
  const [previewOpen, setPreviewOpen] = useState(false);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [executing, setExecuting] = useState(false);
  const [previewData, setPreviewData] = useState<ActionPreviewPayload | null>(null);
  const [previewError, setPreviewError] = useState<string | null>(null);
  const wrapRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!popoverOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setPopoverOpen(false);
    };
    const onDocClick = (e: MouseEvent) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target as Node)) {
        setPopoverOpen(false);
      }
    };
    window.addEventListener("keydown", onKey);
    document.addEventListener("mousedown", onDocClick);
    return () => {
      window.removeEventListener("keydown", onKey);
      document.removeEventListener("mousedown", onDocClick);
    };
  }, [popoverOpen]);

  async function handleClick() {
    if (disabled || busy || executing || previewLoading) return;
    if (!onPreview) {
      setExecuting(true);
      try {
        await onRun();
      } catch (err) {
        onError?.(err instanceof Error ? err.message : "Action failed");
      } finally {
        setExecuting(false);
      }
      return;
    }

    setPreviewOpen(true);
    setPreviewLoading(true);
    setPreviewError(null);
    try {
      const data = await onPreview();
      setPreviewData(data);
    } catch (err) {
      setPreviewError(err instanceof Error ? err.message : "Failed to load action preview");
    } finally {
      setPreviewLoading(false);
    }
  }

  async function handleConfirm() {
    setExecuting(true);
    setPreviewError(null);
    try {
      await onRun();
      setPreviewOpen(false);
      setPreviewData(null);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Action failed";
      setPreviewError(msg);
      onError?.(msg);
    } finally {
      setExecuting(false);
    }
  }

  const sizeCls = size === "xs" ? "px-2.5 py-1.5 text-xs" : "px-3.5 py-2 text-xs sm:text-sm";
  const badgeCls = variant === "primary" ? KIND_BADGE_ON_PRIMARY[kind] : KIND_BADGE_CLASSES[kind];

  return (
    <div ref={wrapRef} className="relative inline-flex items-center gap-1">
      <button
        type="button"
        title={title}
        onClick={() => void handleClick()}
        disabled={disabled || busy || executing}
        className={`inline-flex items-center justify-center gap-1.5 rounded-xl font-medium transition disabled:opacity-50 ${sizeCls} ${VARIANT_CLASSES[variant]} ${className}`}
      >
        {busy || executing ? <Loader2 className="w-3.5 h-3.5 animate-spin shrink-0" /> : icon}
        {showKindBadge && (
          <span className={`px-1 py-0.2 rounded border text-[9px] font-bold uppercase tracking-wider ${badgeCls}`}>
            {kind}
          </span>
        )}
        <span>{label}</span>
      </button>

      {whatThisDoes && (
        <button
          type="button"
          onClick={() => setPopoverOpen((v) => !v)}
          aria-expanded={popoverOpen}
          aria-label={`What "${label}" does`}
          className="p-1 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100 transition"
        >
          <HelpCircle className="w-3.5 h-3.5" />
        </button>
      )}

      {popoverOpen && whatThisDoes && (
        <div
          role="tooltip"
          className="absolute left-0 top-full mt-1.5 z-40 w-64 bg-slate-900 text-slate-100 text-xs rounded-xl p-3 shadow-xl border border-slate-800 space-y-1"
        >
          <div className="flex items-center justify-between">
            <span className="font-semibold text-white">{kind} Action</span>
            <span className="text-[10px] font-mono text-slate-400">Esc to close</span>
          </div>
          <p className="text-slate-300 leading-relaxed">{whatThisDoes}</p>
        </div>
      )}

      <ActionPreview
        open={previewOpen}
        preview={previewData}
        loadingPreview={previewLoading}
        executing={executing}
        error={previewError}
        confirmLabel={confirmLabel}
        optionToggle={
          optionToggle
            ? {
                ...optionToggle,
                onChange: (next) => {
                  optionToggle.onChange(next);
                  if (onPreview) {
                    setTimeout(() => {
                      void Promise.resolve(onPreview()).then(setPreviewData).catch(() => {});
                    }, 0);
                  }
                },
              }
            : undefined
        }
        onConfirm={handleConfirm}
        onCancel={() => {
          if (!executing) {
            setPreviewOpen(false);
            setPreviewError(null);
          }
        }}
      />
    </div>
  );
}
