"use client";

import Link from "next/link";
import { Fragment, useCallback, useEffect, useState } from "react";
import {
  AlertCircle,
  ChevronDown,
  ChevronRight,
  TrendingDown,
} from "lucide-react";
import { fixApi, gapsApi, getDefaultClientId, type Gap, type GapDetail } from "@/lib/api";
import { formatDate } from "@/lib/ui";
import ActionButton from "@/components/ActionButton";
import ActionReceipt, { makeReceiptId, type ReceiptData } from "@/components/ActionReceipt";

const FILTERS = [
  { key: "all", label: "All" },
  { key: "open", label: "Open" },
  { key: "in_progress", label: "In progress" },
  { key: "won", label: "Won" },
  { key: "dismissed", label: "Dismissed" },
] as const;

function gapStatusClass(status: string): string {
  switch (status) {
    case "open":
      return "bg-amber-50 text-amber-700 border-amber-200";
    case "in_progress":
      return "bg-sky-50 text-sky-700 border-sky-200";
    case "won":
      return "bg-emerald-50 text-emerald-700 border-emerald-200";
    default:
      return "bg-slate-100 text-slate-600 border-slate-200";
  }
}

function GapTypeBadge({ gapType }: { gapType: string }) {
  if (gapType === "slipped") {
    return (
      <span className="inline-flex items-center text-amber-700 font-medium">
        <TrendingDown className="w-4 h-4 mr-1.5" /> Ranking slipped
      </span>
    );
  }
  return (
    <span className="inline-flex items-center text-rose-700 font-medium">
      <AlertCircle className="w-4 h-4 mr-1.5" /> {gapType.replace(/_/g, " ")}
    </span>
  );
}

function EvidencePanel({ detail }: { detail: GapDetail }) {
  return (
    <div className="space-y-4">
      <div className="text-sm text-slate-600 bg-slate-50 border border-slate-100 rounded-lg px-3 py-2">{detail.why}</div>

      {Object.entries(detail.details).filter(([, v]) => ["string", "number", "boolean"].includes(typeof v)).length > 0 && (
        <div className="flex flex-wrap gap-x-6 gap-y-1 text-xs text-slate-500">
          {Object.entries(detail.details)
            .filter(([, v]) => ["string", "number", "boolean"].includes(typeof v))
            .map(([k, v]) => (
              <span key={k}>
                <span className="text-slate-400">{k}:</span> {String(v)}
              </span>
            ))}
        </div>
      )}

      {detail.evidence.length === 0 ? (
        <div className="text-sm text-slate-400">No collected answers behind this gap yet.</div>
      ) : (
        <ul className="space-y-3">
          {detail.evidence.map((e) => (
            <li key={e.answer_id} className="border border-slate-100 rounded-lg p-3 bg-slate-50/50">
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <span className="font-medium text-slate-700 capitalize">{e.engine.replace("_", " ")}</span>
                <span className="text-slate-400">run {e.run_index}</span>
                {e.day && <span className="text-slate-400">{formatDate(e.day)}</span>}
                <span
                  className={`px-2 py-0.5 rounded-full border ${
                    e.brand_mentioned
                      ? "bg-emerald-50 text-emerald-700 border-emerald-200"
                      : "bg-slate-100 text-slate-500 border-slate-200"
                  }`}
                >
                  {e.brand_mentioned ? "brand mentioned" : "brand absent"}
                </span>
                {e.competitor_mentioned && (
                  <span className="px-2 py-0.5 rounded-full bg-rose-50 text-rose-700 border border-rose-200">
                    competitor present
                  </span>
                )}
              </div>
              {e.excerpt && (
                <p className="text-sm text-slate-700 mt-2 whitespace-pre-wrap">{e.excerpt}</p>
              )}
              {e.citations.length > 0 && (
                <ul className="mt-2 space-y-0.5">
                  {e.citations.map((c) => (
                    <li key={c.url} className="text-xs truncate">
                      <a
                        href={c.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className={`hover:underline ${c.owned ? "text-emerald-700" : "text-slate-500"}`}
                      >
                        {c.owned ? "[owned] " : ""}
                        {c.title || c.url}
                      </a>
                    </li>
                  ))}
                </ul>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export default function GapsPage() {
  const [clientId, setClientId] = useState<string | null>(null);
  const [gaps, setGaps] = useState<Gap[]>([]);
  const [filter, setFilter] = useState<(typeof FILTERS)[number]["key"]>("open");
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [details, setDetails] = useState<Record<string, GapDetail>>({});
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [reasonTarget, setReasonTarget] = useState<{ gap: Gap; mode: "dismissed" | "won" } | null>(null);
  const [reasonText, setReasonText] = useState("");
  const [manualToggle, setManualToggle] = useState<Record<string, boolean>>({});
  const [receipt, setReceipt] = useState<ReceiptData | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async (cid?: string) => {
    try {
      const client = cid ?? (await getDefaultClientId());
      if (!cid) setClientId(client);
      setGaps(await gapsApi.list(client));
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load gaps");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void (async () => load())();
  }, [load]);

  async function toggleEvidence(gap: Gap) {
    if (expandedId === gap.id) {
      setExpandedId(null);
      return;
    }
    setExpandedId(gap.id);
    if (!details[gap.id] || details[gap.id].status !== gap.status) {
      if (!clientId) return;
      setLoadingDetail(true);
      try {
        const detail = await gapsApi.detail(clientId, gap.id);
        setDetails((prev) => ({ ...prev, [gap.id]: detail }));
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load evidence");
      } finally {
        setLoadingDetail(false);
      }
    }
  }

  async function setStatus(gap: Gap, status: string, opts?: { reason?: string; manual_override?: boolean }) {
    if (!clientId) return;
    setBusy(true);
    setError(null);
    try {
      const updated = await fixApi.mark(clientId, `gap:${gap.id}`, {
        status,
        reason: opts?.reason,
        manual_override: opts?.manual_override,
      });
      await load(clientId);
      setReasonTarget(null);
      setReasonText("");
      setReceipt({
        id: makeReceiptId(`gap-mark-${gap.id}`),
        title:
          status === "won" && opts?.manual_override
            ? "Gap Marked as Won (Manual Override)"
            : `Gap Marked as ${status.replace(/_/g, " ")}`,
        summary: opts?.reason ? `Recorded reason: ${opts.reason}` : "Gap tracking status updated.",
        kind: "MARK",
        tone: "info",
        clientId,
        changes: [{ label: gap.prompt_text ?? "Gap", before: updated.before_status, after: updated.after_status }],
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Status update failed");
    } finally {
      setBusy(false);
    }
  }

  async function verifyGap(gap: Gap) {
    if (!clientId) return;
    setBusy(true);
    setError(null);
    try {
      const res = await fixApi.verify(clientId, `gap:${gap.id}`);
      await load(clientId);
      setReceipt({
        id: makeReceiptId(`gap-verify-${gap.id}`),
        title:
          res.verification_result === "verified_fixed"
            ? "Gap Proven Won by Collection Runs"
            : res.verification_result === "regressed"
              ? "Gap Visibility Regressed"
              : "Gap Still Present",
        summary: res.verification_detail,
        kind: "DO",
        tone:
          res.verification_result === "verified_fixed"
            ? "success"
            : res.verification_result === "regressed"
              ? "error"
              : "partial",
        clientId,
        changes: [{ label: gap.prompt_text ?? "Gap", before: res.before_status, after: res.after_status }],
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Gap verification failed");
    } finally {
      setBusy(false);
    }
  }

  const counts = FILTERS.reduce<Record<string, number>>((acc, f) => {
    acc[f.key] = f.key === "all" ? gaps.length : gaps.filter((g) => g.status === f.key).length;
    return acc;
  }, {});
  const visible = filter === "all" ? gaps : gaps.filter((g) => g.status === filter);

  return (
    <section id="gaps" className="space-y-6">
      <div className="flex justify-between items-end flex-wrap gap-3">
        <div>
          <h2 className="text-xl font-semibold tracking-tight text-slate-900">Gaps &amp; Slips</h2>
          <p className="text-slate-600 text-sm mt-0.5">
            Automatically detected visibility losses and competitor citations. Gaps close as <strong>Won</strong> automatically only when later collection runs show brand visibility.
          </p>
        </div>
        <Link
          href="/ops/fix"
          className="px-3 py-2 rounded-lg border border-sky-200 bg-sky-50 text-sky-800 hover:bg-sky-100 text-xs font-semibold"
        >
          Open Unified Fix Queue →
        </Link>
      </div>

      <ActionReceipt receipt={receipt} onClose={() => setReceipt(null)} />

      {error && (
        <div className="text-sm text-rose-600 bg-rose-50 border border-rose-200 rounded-lg px-4 py-3">{error}</div>
      )}

      <div className="flex flex-wrap gap-2">
        {FILTERS.map((f) => (
          <button
            key={f.key}
            onClick={() => setFilter(f.key)}
            className={`px-3 py-1.5 rounded-lg text-sm border transition ${
              filter === f.key ? "bg-slate-900 text-white border-slate-900" : "bg-white text-slate-600 border-slate-200 hover:bg-slate-50"
            }`}
          >
            {f.label}
            <span className={`ml-1.5 text-xs ${filter === f.key ? "text-slate-300" : "text-slate-400"}`}>{counts[f.key]}</span>
          </button>
        ))}
      </div>

      <div className="bg-white border border-slate-200 rounded-xl shadow-sm overflow-hidden">
        <table className="w-full text-left text-sm">
          <thead className="bg-slate-50 border-b border-slate-200 text-slate-500">
            <tr>
              <th className="px-6 py-4 font-medium">Issue Type</th>
              <th className="px-6 py-4 font-medium">Query / Prompt</th>
              <th className="px-6 py-4 font-medium">Detected</th>
              <th className="px-6 py-4 font-medium">Status</th>
              <th className="px-6 py-4 font-medium text-right">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {loading ? (
              <tr>
                <td colSpan={5} className="px-6 py-8 text-center text-slate-400">
                  Analyzing latest rollup…
                </td>
              </tr>
            ) : visible.length === 0 ? (
              <tr>
                <td colSpan={5} className="px-6 py-8 text-center text-slate-400">
                  {filter === "open" ? "No open gaps — nothing slipped and no competitor is outranking you." : "Nothing in this status."}
                </td>
              </tr>
            ) : (
              visible.map((g) => (
                <Fragment key={g.id}>
                  <tr className="hover:bg-slate-50/50 transition-colors align-top">
                    <td className="px-6 py-4">
                      <GapTypeBadge gapType={g.gap_type} />
                    </td>
                    <td className="px-6 py-4 font-medium text-slate-900 max-w-md">{g.prompt_text || g.prompt_id || "—"}</td>
                    <td className="px-6 py-4 text-slate-600 whitespace-nowrap">
                      {g.detected_at ? formatDate(g.detected_at) : "—"}
                    </td>
                    <td className="px-6 py-4 space-y-1">
                      <span className={`px-2.5 py-1 rounded-full text-xs font-medium border capitalize ${gapStatusClass(g.status)}`}>
                        {g.status.replace("_", " ")}
                      </span>
                      {g.manual_override && (
                        <div className="text-[11px] text-amber-700 font-medium">
                          Manual override{g.manual_override_reason ? `: ${g.manual_override_reason}` : ""}
                        </div>
                      )}
                      {g.ignore_reason && (
                        <div className="text-[11px] text-slate-500">Reason: {g.ignore_reason}</div>
                      )}
                      {g.verification_result && (
                        <div className="text-[11px] text-slate-600">{g.verification_result.replace(/_/g, " ")}</div>
                      )}
                    </td>
                    <td className="px-6 py-4 text-right whitespace-nowrap space-x-1.5">
                      <button
                        type="button"
                        onClick={() => void toggleEvidence(g)}
                        className="inline-flex items-center text-slate-500 hover:text-slate-800 text-sm font-medium mr-1"
                      >
                        {expandedId === g.id ? (
                          <ChevronDown className="w-4 h-4 mr-1" />
                        ) : (
                          <ChevronRight className="w-4 h-4 mr-1" />
                        )}
                        Evidence
                      </button>
                      {g.prompt_id && (
                        <ActionButton
                          label="Verify"
                          kind="DO"
                          variant="subtle"
                          size="xs"
                          busy={busy}
                          whatThisDoes="Checks recent collection answers for brand visibility and marks Won automatically only when proved."
                          onPreview={clientId ? () => fixApi.previewVerify(clientId, `gap:${g.id}`) : undefined}
                          onRun={() => verifyGap(g)}
                        />
                      )}
                      {g.status === "open" && (
                        <ActionButton
                          label="Mark in progress"
                          kind="MARK"
                          variant="subtle"
                          size="xs"
                          busy={busy}
                          whatThisDoes="Updates only the gap status label to in progress."
                          onRun={() => setStatus(g, "in_progress")}
                        />
                      )}
                      {(g.status === "open" || g.status === "in_progress") && (
                        <>
                          <button
                            type="button"
                            onClick={() => {
                              setReasonTarget({ gap: g, mode: "dismissed" });
                              setReasonText("");
                            }}
                            disabled={busy}
                            className="px-2 py-1 rounded border border-slate-200 text-xs text-slate-600 hover:bg-slate-50"
                          >
                            Dismiss (reason)
                          </button>
                          <button
                            type="button"
                            onClick={() =>
                              setManualToggle((prev) => ({ ...prev, [g.id]: !prev[g.id] }))
                            }
                            className="text-xs text-slate-400 hover:text-slate-700 underline"
                          >
                            Override
                          </button>
                        </>
                      )}
                      {(g.status === "won" || g.status === "dismissed") && (
                        <ActionButton
                          label="Mark open"
                          kind="MARK"
                          variant="subtle"
                          size="xs"
                          busy={busy}
                          whatThisDoes="Reopens this gap back to open."
                          onRun={() => setStatus(g, "open")}
                        />
                      )}
                    </td>
                  </tr>
                  {manualToggle[g.id] && (g.status === "open" || g.status === "in_progress") && (
                    <tr className="bg-amber-50/60">
                      <td colSpan={5} className="px-6 py-2.5 text-xs flex items-center justify-between gap-3">
                        <span className="text-amber-900">
                          Gaps normally close automatically on proving collection runs. Manual override requires a documented reason:
                        </span>
                        <button
                          type="button"
                          onClick={() => {
                            setReasonTarget({ gap: g, mode: "won" });
                            setReasonText("");
                          }}
                          className="px-2.5 py-1 rounded bg-white border border-amber-300 text-amber-900 font-medium"
                        >
                          Mark as won (manual override)
                        </button>
                      </td>
                    </tr>
                  )}
                  {reasonTarget?.gap.id === g.id && (
                    <tr className="bg-slate-50">
                      <td colSpan={5} className="px-6 py-3">
                        <div className="flex items-center gap-2 text-xs">
                          <input
                            type="text"
                            value={reasonText}
                            onChange={(e) => setReasonText(e.target.value)}
                            placeholder={
                              reasonTarget.mode === "won"
                                ? "Required manual override reason (min 5 chars)…"
                                : "Required dismiss reason (min 3 chars)…"
                            }
                            className="flex-1 px-3 py-1.5 border border-slate-300 rounded-lg bg-white"
                          />
                          <button
                            type="button"
                            disabled={busy || reasonText.trim().length < (reasonTarget.mode === "won" ? 5 : 3)}
                            onClick={() =>
                              void setStatus(g, reasonTarget.mode, {
                                reason: reasonText.trim(),
                                manual_override: reasonTarget.mode === "won",
                              })
                            }
                            className="px-3 py-1.5 rounded-lg bg-slate-900 text-white font-medium disabled:opacity-40"
                          >
                            Save
                          </button>
                          <button
                            type="button"
                            onClick={() => setReasonTarget(null)}
                            className="px-2.5 py-1.5 rounded-lg border border-slate-200 text-slate-600"
                          >
                            Cancel
                          </button>
                        </div>
                      </td>
                    </tr>
                  )}
                  {expandedId === g.id && (
                    <tr className="bg-slate-50/70">
                      <td colSpan={5} className="px-6 py-4">
                        {loadingDetail && !details[g.id] ? (
                          <div className="text-sm text-slate-400">Loading evidence…</div>
                        ) : details[g.id] ? (
                          <EvidencePanel detail={details[g.id]} />
                        ) : (
                          <div className="text-sm text-slate-400">Evidence unavailable.</div>
                        )}
                      </td>
                    </tr>
                  )}
                </Fragment>
              ))
            )}
          </tbody>
        </table>
      </div>

      <p className="text-xs text-slate-400">
        Evidence shows the raw collected answers the detector ran on. Statuses move open → in progress → won; dismissed gaps
        keep their history.
      </p>
    </section>
  );
}
