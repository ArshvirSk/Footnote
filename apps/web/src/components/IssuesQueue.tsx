"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Copy,
  Download,
  ExternalLink,
  RefreshCw,
  ShieldAlert,
  Wrench,
  XCircle,
} from "lucide-react";
import {
  fixApi,
  type DevFixSnippetResponse,
  type UnifiedIssue,
  type UnifiedIssuesResponse,
} from "../lib/api";
import ActionButton from "./ActionButton";
import ActionReceipt, { makeReceiptId, type ReceiptData } from "./ActionReceipt";

interface IssuesQueueProps {
  clientId: string | null;
  highlightKey?: string | null;
  onLoaded?: (data: UnifiedIssuesResponse) => void;
}

type FilterKey = "unresolved" | "do" | "draft" | "cannot_fix" | "resolved";

const SEVERITY_BADGE: Record<string, string> = {
  critical: "bg-rose-50 text-rose-700 border-rose-200",
  high: "bg-orange-50 text-orange-700 border-orange-200",
  medium: "bg-amber-50 text-amber-700 border-amber-200",
  low: "bg-slate-50 text-slate-600 border-slate-200",
};

function verificationBadge(res: UnifiedIssue["verification_result"]) {
  if (res === "verified_fixed") {
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-medium bg-emerald-50 text-emerald-700 border border-emerald-200">
        <CheckCircle2 className="w-3 h-3" /> Verified fixed
      </span>
    );
  }
  if (res === "regressed") {
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-medium bg-rose-50 text-rose-700 border border-rose-200">
        <AlertTriangle className="w-3 h-3" /> Regressed
      </span>
    );
  }
  if (res === "still_present") {
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-medium bg-amber-50 text-amber-700 border border-amber-200">
        <XCircle className="w-3 h-3" /> Still present
      </span>
    );
  }
  return null;
}

function isUnresolved(issue: UnifiedIssue): boolean {
  return issue.status === "open" || issue.status === "in_progress" || issue.status === "verified_published";
}

async function copyTextSafely(value: string): Promise<boolean> {
  if (typeof navigator !== "undefined" && navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(value);
      return true;
    } catch {
      // Fallback below
    }
  }
  if (typeof document !== "undefined") {
    const ta = document.createElement("textarea");
    ta.value = value;
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.focus();
    ta.select();
    try {
      return document.execCommand("copy");
    } catch {
      return false;
    } finally {
      document.body.removeChild(ta);
    }
  }
  return false;
}

export default function IssuesQueue({ clientId, highlightKey, onLoaded }: IssuesQueueProps) {
  const [data, setData] = useState<UnifiedIssuesResponse | null>(null);
  const [filter, setFilter] = useState<FilterKey>("unresolved");
  const [loading, setLoading] = useState(Boolean(clientId));
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [expandedEvidence, setExpandedEvidence] = useState<Record<string, boolean>>({});
  const [devSnippets, setDevSnippets] = useState<Record<string, DevFixSnippetResponse>>({});
  const [copiedKey, setCopiedKey] = useState<string | null>(null);
  const [reasonPromptKey, setReasonPromptKey] = useState<{ key: string; mode: "ignored" | "dismissed" | "won" } | null>(null);
  const [reasonText, setReasonText] = useState("");
  const [manualOverrideOpen, setManualOverrideOpen] = useState<Record<string, boolean>>({});
  const [receipt, setReceipt] = useState<ReceiptData | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!clientId) return;
    setLoading(true);
    setError(null);
    try {
      const res = await fixApi.issues(clientId);
      setData(res);
      onLoaded?.(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load issues queue");
    } finally {
      setLoading(false);
    }
  }, [clientId, onLoaded]);

  useEffect(() => {
    if (!clientId) return;
    let cancelled = false;
    fixApi
      .issues(clientId)
      .then((res) => {
        if (cancelled) return;
        setData(res);
        setError(null);
        onLoaded?.(res);
      })
      .catch((err) => {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Failed to load issues queue");
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [clientId, onLoaded]);

  async function handleFixNow(issue: UnifiedIssue) {
    if (!clientId) return;
    setBusyKey(issue.issue_key);
    setError(null);
    try {
      const res = await fixApi.apply(clientId, issue.issue_key);
      await load();
      setReceipt({
        id: makeReceiptId(`fix-apply-${issue.issue_key}`),
        title: "Platform Fix Applied",
        summary: res.detail,
        kind: "DO",
        tone: "success",
        clientId,
        changes: [
          {
            label: issue.what_wrong,
            before: String(res.before.status ?? "open"),
            after: String(res.after.status ?? "updated"),
          },
        ],
        primaryLink: res.target_href || issue.target_href
          ? { href: res.target_href ?? issue.target_href!, label: "View affected record" }
          : undefined,
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Fix action failed");
    } finally {
      setBusyKey(null);
    }
  }

  async function handleDraftDevFix(issue: UnifiedIssue) {
    if (!clientId) return;
    setBusyKey(issue.issue_key);
    setError(null);
    try {
      const res = await fixApi.draft(clientId, issue.issue_key);
      setDevSnippets((prev) => ({ ...prev, [issue.issue_key]: res }));
      setReceipt({
        id: makeReceiptId(`fix-draft-${issue.issue_key}`),
        title: "Developer Fix Draft Generated",
        summary: `Ready-to-paste fix generated for ${res.rule}. This status stays open until the client developer deploys it and you run Verify.`,
        kind: "DRAFT",
        tone: "info",
        clientId,
        changes: [{ label: "Finding status", before: issue.status, after: `${issue.status} (awaiting deploy)` }],
        notChanged: ["Client domain HTML / server config (not edited by Footnote)"],
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to generate dev brief");
    } finally {
      setBusyKey(null);
    }
  }

  async function handleVerify(issue: UnifiedIssue) {
    if (!clientId) return;
    setBusyKey(issue.issue_key);
    setError(null);
    try {
      const res = await fixApi.verify(clientId, issue.issue_key);
      await load();
      setReceipt({
        id: makeReceiptId(`fix-verify-${issue.issue_key}`),
        title:
          res.verification_result === "verified_fixed"
            ? "Fix Verified"
            : res.verification_result === "regressed"
              ? "Issue Regressed"
              : "Verification Check Complete — Still Present",
        summary: res.verification_detail,
        kind: "DO",
        tone:
          res.verification_result === "verified_fixed"
            ? "success"
            : res.verification_result === "regressed"
              ? "error"
              : "partial",
        clientId,
        changes: [
          {
            label: issue.what_wrong,
            before: res.before_status,
            after: res.after_status,
          },
        ],
        notChanged: ["Unrelated audit rules and prompts were not re-crawled or charged."],
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Verification check failed");
    } finally {
      setBusyKey(null);
    }
  }

  async function handleMarkStatus(
    issue: UnifiedIssue,
    nextStatus: string,
    opts?: { reason?: string; manual_override?: boolean },
  ) {
    if (!clientId) return;
    setBusyKey(issue.issue_key);
    setError(null);
    try {
      const res = await fixApi.mark(clientId, issue.issue_key, {
        status: nextStatus,
        reason: opts?.reason,
        manual_override: opts?.manual_override,
      });
      setReasonPromptKey(null);
      setReasonText("");
      await load();
      setReceipt({
        id: makeReceiptId(`fix-mark-${issue.issue_key}`),
        title: `Marked as ${nextStatus.replace(/_/g, " ")}`,
        summary: opts?.reason ? `Recorded reason: ${opts.reason}` : "Status label updated.",
        kind: "MARK",
        tone: "info",
        clientId,
        changes: [
          {
            label: issue.what_wrong,
            before: res.before_status,
            after: res.after_status,
          },
        ],
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Status update failed");
    } finally {
      setBusyKey(null);
    }
  }

  function downloadBrief(snippet: DevFixSnippetResponse) {
    const blob = new Blob([snippet.dev_brief_md], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = snippet.filename;
    link.click();
    URL.revokeObjectURL(url);
  }

  const allIssues = data?.issues ?? [];
  const counts: Record<FilterKey, number> = {
    unresolved: allIssues.filter(isUnresolved).length,
    do: allIssues.filter((i) => isUnresolved(i) && i.remediation_mode === "do").length,
    draft: allIssues.filter((i) => isUnresolved(i) && i.remediation_mode === "draft").length,
    cannot_fix: allIssues.filter((i) => isUnresolved(i) && i.remediation_mode === "cannot_fix").length,
    resolved: allIssues.filter((i) => !isUnresolved(i)).length,
  };

  const visible = allIssues.filter((i) => {
    if (filter === "unresolved") return isUnresolved(i);
    if (filter === "do") return isUnresolved(i) && i.remediation_mode === "do";
    if (filter === "draft") return isUnresolved(i) && i.remediation_mode === "draft";
    if (filter === "cannot_fix") return isUnresolved(i) && i.remediation_mode === "cannot_fix";
    return !isUnresolved(i);
  });

  return (
    <div className="space-y-4">
      <ActionReceipt receipt={receipt} onClose={() => setReceipt(null)} />
      {error && (
        <div className="text-sm text-rose-700 bg-rose-50 border border-rose-200 rounded-xl px-4 py-3">
          {error}
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap gap-2">
          {(
            [
              { key: "unresolved", label: "Prioritized Open" },
              { key: "do", label: "Fix Now (Platform DO)" },
              { key: "draft", label: "Dev Briefs (DRAFT)" },
              { key: "cannot_fix", label: "External / Waiting" },
              { key: "resolved", label: "Verified / Closed" },
            ] as const
          ).map((tab) => (
            <button
              key={tab.key}
              type="button"
              onClick={() => setFilter(tab.key)}
              className={`px-3 py-1.5 rounded-lg text-xs font-medium border transition ${
                filter === tab.key
                  ? "bg-slate-900 text-white border-slate-900"
                  : "bg-white text-slate-600 border-slate-200 hover:bg-slate-50"
              }`}
            >
              {tab.label} <span className="opacity-70 ml-1">{counts[tab.key]}</span>
            </button>
          ))}
        </div>

        <button
          type="button"
          onClick={() => void load()}
          disabled={loading}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 text-xs font-medium text-slate-700"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
          Refresh queue
        </button>
      </div>

      {loading && !data ? (
        <div className="bg-white border border-slate-200 rounded-xl p-8 text-center text-sm text-slate-400">
          Merging site audit findings, gaps, failed runs, decay signals, and integrations…
        </div>
      ) : visible.length === 0 ? (
        <div className="bg-white border border-slate-200 rounded-xl p-8 text-center text-sm text-slate-500">
          No issues match this filter.
        </div>
      ) : (
        <div className="space-y-3">
          {visible.map((issue) => {
            const snippet = devSnippets[issue.issue_key];
            const showEvidence = !!expandedEvidence[issue.issue_key];
            const isHighlighted = highlightKey === issue.issue_key;
            const isAskingReason = reasonPromptKey?.key === issue.issue_key;
            const showManualWin = !!manualOverrideOpen[issue.issue_key];

            return (
              <div
                key={issue.issue_key}
                id={issue.issue_key}
                className={`bg-white border rounded-xl p-5 shadow-xs space-y-3 ${
                  isHighlighted ? "border-sky-400 ring-2 ring-sky-100" : "border-slate-200"
                }`}
              >
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="space-y-1.5 min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span
                        className={`px-2 py-0.5 rounded text-[10px] font-bold uppercase border ${
                          SEVERITY_BADGE[issue.severity] ?? SEVERITY_BADGE.low
                        }`}
                      >
                        {issue.severity} · impact {issue.impact_score}
                      </span>
                      <span className="px-2 py-0.5 rounded text-[10px] font-semibold uppercase bg-slate-100 text-slate-700">
                        {issue.source_type.replace(/_/g, " ")}
                      </span>
                      <span className="px-2 py-0.5 rounded text-[10px] font-medium bg-indigo-50 text-indigo-700 border border-indigo-200">
                        Owner: {issue.owner_label}
                      </span>
                      <span className="px-2 py-0.5 rounded-full text-[11px] bg-slate-100 text-slate-600 capitalize">
                        {issue.status.replace(/_/g, " ")}
                      </span>
                      {verificationBadge(issue.verification_result)}
                      {issue.manual_override && (
                        <span className="px-2 py-0.5 rounded-full text-[11px] bg-amber-50 text-amber-800 border border-amber-200">
                          Manual override
                        </span>
                      )}
                    </div>

                    <h3 className="text-sm font-semibold text-slate-900">{issue.what_wrong}</h3>
                    <p className="text-xs text-slate-600">
                      <strong className="font-medium text-slate-700">Why it matters for AI visibility:</strong>{" "}
                      {issue.why_matters}
                    </p>
                    {issue.verification_detail && (
                      <p className="text-xs text-slate-600 bg-slate-50 border border-slate-200 rounded-lg px-2.5 py-1.5">
                        <strong>Latest check:</strong> {issue.verification_detail}
                      </p>
                    )}
                    {issue.ignore_reason && (
                      <p className="text-xs text-slate-500">
                        <strong>Recorded ignore reason:</strong> {issue.ignore_reason}
                      </p>
                    )}
                    {issue.manual_override && issue.manual_override_reason && (
                      <p className="text-xs text-amber-800">
                        <strong>Manual override reason:</strong> {issue.manual_override_reason}
                      </p>
                    )}
                  </div>

                  {/* Primary Action Controls */}
                  <div className="flex flex-wrap items-center gap-2 shrink-0">
                    {issue.remediation_mode === "do" && issue.action_label && (
                      <ActionButton
                        label={issue.action_label}
                        kind="DO"
                        variant="primary"
                        size="sm"
                        busy={busyKey === issue.issue_key}
                        icon={<Wrench className="w-3.5 h-3.5" />}
                        whatThisDoes="Platform performs a concrete state/brief/collection remediation for this issue."
                        onPreview={() => fixApi.previewApply(clientId!, issue.issue_key)}
                        onRun={() => handleFixNow(issue)}
                      />
                    )}

                    {issue.remediation_mode === "draft" && issue.action_label && (
                      <ActionButton
                        label={issue.action_label}
                        kind="DRAFT"
                        variant="secondary"
                        size="sm"
                        busy={busyKey === issue.issue_key}
                        whatThisDoes="Generates ready-to-paste code and a Markdown dev brief for the client developer. Does not modify their website."
                        onPreview={() => fixApi.previewDraft(clientId!, issue.issue_key)}
                        onRun={() => handleDraftDevFix(issue)}
                      />
                    )}

                    {issue.verify_supported && (
                      <ActionButton
                        label="Verify this fix"
                        kind="DO"
                        variant="subtle"
                        size="sm"
                        busy={busyKey === issue.issue_key}
                        whatThisDoes="Re-checks ONLY this issue (single URL rule check or latest prompt answers) without running a full site crawl."
                        onPreview={() => fixApi.previewVerify(clientId!, issue.issue_key)}
                        onRun={() => handleVerify(issue)}
                      />
                    )}
                  </div>
                </div>

                {/* Honest cannot-auto-fix notice */}
                {issue.cannot_fix_reason && (
                  <div className="text-xs text-slate-600 bg-slate-50 border border-slate-200 rounded-lg px-3 py-2 flex items-start gap-2">
                    <ShieldAlert className="w-3.5 h-3.5 text-slate-500 shrink-0 mt-0.5" />
                    <span>{issue.cannot_fix_reason}</span>
                  </div>
                )}

                {/* Developer fix snippet & download */}
                {snippet && (
                  <div className="border border-violet-200 bg-violet-50/40 rounded-xl p-4 space-y-2.5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <span className="text-xs font-semibold text-violet-900">
                          Client Developer Fix ({snippet.rule})
                        </span>
                        <p className="text-xs text-violet-800">{snippet.instructions}</p>
                      </div>
                      <div className="flex items-center gap-2">
                        <button
                          type="button"
                          onClick={async () => {
                            const ok = await copyTextSafely(snippet.snippet_code);
                            if (ok) {
                              setCopiedKey(issue.issue_key);
                              setTimeout(() => setCopiedKey(null), 2000);
                            } else {
                              setError("Clipboard permission blocked — select the snippet and copy manually.");
                            }
                          }}
                          className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-white border border-violet-200 text-xs font-medium text-violet-900 hover:bg-violet-50"
                        >
                          {copiedKey === issue.issue_key ? <Check className="w-3.5 h-3.5 text-emerald-600" /> : <Copy className="w-3.5 h-3.5" />}
                          {copiedKey === issue.issue_key ? "Copied" : "Copy"}
                        </button>
                        <button
                          type="button"
                          onClick={() => downloadBrief(snippet)}
                          className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-violet-900 text-white text-xs font-medium hover:bg-violet-800"
                        >
                          <Download className="w-3.5 h-3.5" />
                          Download dev brief
                        </button>
                      </div>
                    </div>
                    <pre className="text-xs font-mono bg-slate-900 text-slate-100 rounded-lg p-3 overflow-x-auto">
                      {snippet.snippet_code}
                    </pre>
                  </div>
                )}

                {/* Bottom row: Evidence toggle, links, and explicit MARK controls */}
                <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-100 text-xs">
                  <div className="flex items-center gap-3">
                    <button
                      type="button"
                      onClick={() =>
                        setExpandedEvidence((prev) => ({
                          ...prev,
                          [issue.issue_key]: !prev[issue.issue_key],
                        }))
                      }
                      className="inline-flex items-center gap-1 text-slate-600 hover:text-slate-900 font-medium"
                    >
                      {showEvidence ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronRight className="w-3.5 h-3.5" />}
                      Evidence ({issue.evidence.length})
                    </button>
                    {issue.target_href && (
                      <Link
                        href={issue.target_href}
                        className="inline-flex items-center gap-1 text-sky-700 hover:underline font-medium"
                      >
                        Inspect source <ExternalLink className="w-3 h-3" />
                      </Link>
                    )}
                  </div>

                  {(issue.source_type === "audit_finding" || issue.source_type === "gap") && (
                    <div className="flex flex-wrap items-center gap-2">
                      {issue.status === "open" && (
                        <ActionButton
                          label="Mark as in progress"
                          kind="MARK"
                          variant="subtle"
                          size="xs"
                          busy={busyKey === issue.issue_key}
                          whatThisDoes="Updates only the tracking label to in progress."
                          onRun={() => handleMarkStatus(issue, "in_progress")}
                        />
                      )}
                      {isUnresolved(issue) && (
                        <button
                          type="button"
                          onClick={() => {
                            setReasonPromptKey({
                              key: issue.issue_key,
                              mode: issue.source_type === "gap" ? "dismissed" : "ignored",
                            });
                            setReasonText("");
                          }}
                          className="px-2 py-1 rounded border border-slate-200 text-slate-600 hover:bg-slate-50 font-medium"
                        >
                          {issue.source_type === "gap" ? "Mark as dismissed" : "Mark as ignored"}
                        </button>
                      )}
                      {issue.source_type === "gap" && isUnresolved(issue) && (
                        <button
                          type="button"
                          onClick={() =>
                            setManualOverrideOpen((prev) => ({ ...prev, [issue.issue_key]: !prev[issue.issue_key] }))
                          }
                          className="text-slate-400 hover:text-slate-700 underline"
                        >
                          Manual override
                        </button>
                      )}
                      {!isUnresolved(issue) && (
                        <ActionButton
                          label="Mark as open"
                          kind="MARK"
                          variant="subtle"
                          size="xs"
                          busy={busyKey === issue.issue_key}
                          whatThisDoes="Reopens this issue status label back to open."
                          onRun={() => handleMarkStatus(issue, "open")}
                        />
                      )}
                    </div>
                  )}
                </div>

                {/* Secondary manual-override won section for gaps */}
                {showManualWin && issue.source_type === "gap" && isUnresolved(issue) && (
                  <div className="bg-amber-50/70 border border-amber-200 rounded-lg p-3 flex flex-wrap items-center justify-between gap-2 text-xs">
                    <span className="text-amber-900">
                      Gaps automatically close as <strong>won</strong> when later collection runs cite or mention your brand. Use manual override only with documented external proof:
                    </span>
                    <button
                      type="button"
                      onClick={() => {
                        setReasonPromptKey({ key: issue.issue_key, mode: "won" });
                        setReasonText("");
                      }}
                      className="px-2.5 py-1 rounded bg-white border border-amber-300 text-amber-900 font-medium hover:bg-amber-50"
                    >
                      Mark as won (manual override)
                    </button>
                  </div>
                )}

                {/* Recorded reason prompt */}
                {isAskingReason && (
                  <div className="bg-slate-50 border border-slate-200 rounded-lg p-3 space-y-2 text-xs">
                    <div className="font-medium text-slate-800">
                      {reasonPromptKey.mode === "won"
                        ? "Manual override reason required (documented as manual override):"
                        : `Reason required to mark as ${reasonPromptKey.mode}:`}
                    </div>
                    <div className="flex gap-2">
                      <input
                        type="text"
                        value={reasonText}
                        onChange={(e) => setReasonText(e.target.value)}
                        placeholder="Enter concrete reason (min 5 characters)…"
                        className="flex-1 px-3 py-1.5 rounded-lg border border-slate-300 bg-white text-slate-800"
                      />
                      <button
                        type="button"
                        disabled={reasonText.trim().length < (reasonPromptKey.mode === "won" ? 5 : 3) || busyKey === issue.issue_key}
                        onClick={() =>
                          void handleMarkStatus(issue, reasonPromptKey.mode, {
                            reason: reasonText.trim(),
                            manual_override: reasonPromptKey.mode === "won",
                          })
                        }
                        className="px-3 py-1.5 rounded-lg bg-slate-900 text-white font-medium disabled:opacity-40"
                      >
                        Save status
                      </button>
                      <button
                        type="button"
                        onClick={() => setReasonPromptKey(null)}
                        className="px-2.5 py-1.5 rounded-lg border border-slate-200 text-slate-600"
                      >
                        Cancel
                      </button>
                    </div>
                  </div>
                )}

                {showEvidence && (
                  <div className="bg-slate-50 border border-slate-200 rounded-lg p-3 space-y-1.5 text-xs text-slate-700">
                    {issue.evidence.map((line) => (
                      <div key={line}>• {line}</div>
                    ))}
                    {issue.proof_runs.length > 0 && (
                      <div className="pt-1 text-emerald-700 font-medium">
                        Proof runs: {issue.proof_runs.map((pr) => `${pr.engine} #${pr.run_index}`).join(", ")}
                      </div>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
