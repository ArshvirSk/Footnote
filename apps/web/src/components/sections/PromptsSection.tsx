"use client";

import { Fragment, useEffect, useState } from "react";
import Link from "next/link";
import { Plus, Play, Search, Check, X, Pencil, RotateCcw, Target, Upload, Download } from "lucide-react";
import {
  collectionApi,
  getDefaultClientId,
  promptsApi,
  researchApi,
  type CollectionHealth,
  type EngineType,
  type PromptCandidate,
  type PromptListItem,
} from "@/lib/api";
import { pct } from "@/lib/ui";
import ActionButton from "@/components/ActionButton";
import ActionReceipt, { type ReceiptData } from "@/components/ActionReceipt";

const ALL_ENGINES: EngineType[] = ["chatgpt", "gemini", "perplexity", "claude", "grok", "google_aio"];
const MAX_ACTIVE_PROMPTS = 125;

function engineDot(status: string | undefined): string {
  switch (status) {
    case "succeeded":
      return "bg-emerald-500";
    case "failed":
      return "bg-rose-500";
    case "queued":
    case "running":
      return "bg-amber-400";
    default:
      return "bg-slate-300";
  }
}

/** 14-day mention-rate sparkline (empty state when nothing was collected). */
function Sparkline({ series }: { series: { day: string; runs: number; mentioned: number }[] }) {
  if (series.length === 0) {
    return <span className="text-slate-300 text-xs">no runs</span>;
  }
  const width = 84;
  const height = 22;
  const step = series.length > 1 ? width / (series.length - 1) : width;
  const points = series.map((p, i) => {
    const rate = p.runs > 0 ? p.mentioned / p.runs : 0;
    return `${(i * step).toFixed(1)},${(height - rate * (height - 2) - 1).toFixed(1)}`;
  });
  const last = series[series.length - 1];
  const lastRate = last.runs > 0 ? last.mentioned / last.runs : 0;
  return (
    <span className="inline-flex items-center gap-1.5" title={`Last day: ${(lastRate * 100).toFixed(0)}% visible`}>
      <svg width={width} height={height} aria-hidden="true">
        <polyline points={points.join(" ")} fill="none" stroke="#10b981" strokeWidth="1.5" />
      </svg>
      <span className="text-xs text-slate-500">{(lastRate * 100).toFixed(0)}%</span>
    </span>
  );
}

function CollectionHealthPanel({
  clientId,
  health,
  onEngineCheck,
  onRunAll,
  onSimulate,
  running,
  checkingEngines,
}: {
  clientId: string | null;
  health: CollectionHealth | null;
  onEngineCheck: () => Promise<void> | void;
  onRunAll: () => Promise<void> | void;
  onSimulate: () => Promise<void> | void;
  running: boolean;
  checkingEngines: boolean;
}) {
  if (!health) return null;
  return (
    <div className="bg-white border border-slate-200 rounded-xl shadow-sm p-5 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="font-medium text-slate-900">Collection health (last {health.days} days)</h2>
          {health.configured_engines && (
            <p className="text-xs text-slate-500 mt-0.5">
              Configured live keys:{" "}
              {health.configured_engines.length > 0 ? (
                <span className="font-medium text-slate-700">{health.configured_engines.join(", ")}</span>
              ) : (
                <span className="text-amber-700">none — use Simulate Demo Run or add keys in .env</span>
              )}
            </p>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {health.mock_mode && health.is_demo && (
            <span className="px-2 py-0.5 rounded-full text-xs font-medium bg-amber-50 text-amber-700 border border-amber-200">
              Mock collection (no API keys)
            </span>
          )}
          {health.mock_runs > 0 && (
            <span className="px-2 py-0.5 rounded-full text-xs font-medium bg-slate-100 text-slate-600 border border-slate-200">
              {health.mock_runs} simulated runs
            </span>
          )}
          {health.is_demo ? (
            <ActionButton
              label="Simulate Demo Collection"
              kind="DO"
              variant="soft"
              size="xs"
              busy={running}
              whatThisDoes="Queues simulated (-mock) answer runs without calling paid LLM APIs."
              onPreview={clientId ? () => collectionApi.previewRunNow(clientId, undefined, true) : undefined}
              onRun={onSimulate}
            />
          ) : (
            <span
              className="px-2 py-0.5 rounded-full text-[11px] font-medium bg-emerald-50 text-emerald-700 border border-emerald-200"
              title="Simulated (-mock) collection is disabled on real non-demo websites."
            >
              Live API only (real website)
            </span>
          )}
          <ActionButton
            label={checkingEngines ? "Checking…" : "Engine check"}
            kind="DO"
            variant="secondary"
            size="xs"
            busy={checkingEngines || running}
            whatThisDoes="Sends 1 minimal live API call per configured engine to verify keys and credits before running."
            onPreview={clientId ? () => collectionApi.previewEngineCheck(clientId) : undefined}
            onRun={onEngineCheck}
          />
          <ActionButton
            label={running ? "Collecting…" : "Run Live Collection"}
            kind="DO"
            variant="primary"
            size="xs"
            busy={running}
            icon={<Play className="w-3.5 h-3.5" />}
            whatThisDoes="Executes active tracked prompts against configured live AI engines and extracts mentions + citations."
            onPreview={clientId ? () => collectionApi.previewRunNow(clientId, undefined, false) : undefined}
            onRun={onRunAll}
          />
        </div>
      </div>

      {health.scheduled === 0 ? (
        <div className="text-sm text-slate-500">
          No runs scheduled yet. Start a batch with <span className="font-medium text-slate-700">Run all now</span> —
          the nightly scheduler does this automatically once a worker is running.
        </div>
      ) : (
        <>
          <div className="flex flex-wrap items-end gap-6">
            <div>
              <div className="text-3xl font-semibold text-slate-900">{pct(health.rate)}</div>
              <div className="text-xs text-slate-500 mt-0.5">
                {health.succeeded} of {health.scheduled} runs succeeded
              </div>
            </div>
            <div className="flex flex-wrap gap-2">
              {health.per_engine.map((e) => (
                <span
                  key={e.engine}
                  className="px-2.5 py-1 rounded border border-slate-200 bg-slate-50 text-xs text-slate-600"
                  title={`${e.succeeded} succeeded, ${e.failed} failed, ${e.queued} queued`}
                >
                  <span className={`inline-block w-1.5 h-1.5 rounded-full mr-1.5 ${engineDot(e.failed > 0 ? "failed" : e.queued > 0 ? "queued" : "succeeded")}`} />
                  {e.engine.replace("_", " ")} {e.succeeded}/{e.scheduled}
                </span>
              ))}
            </div>
          </div>

          {health.failures.length > 0 && (
            <div className="border-t border-slate-100 pt-3">
              <div className="text-xs font-medium text-slate-500 uppercase tracking-wide mb-2">
                Failed runs ({health.failed})
              </div>
              <table className="w-full text-left text-xs">
                <tbody className="divide-y divide-slate-100">
                  {health.failures.slice(0, 5).map((f) => (
                    <tr key={f.answer_id}>
                      <td className="py-1.5 pr-3 text-slate-500 whitespace-nowrap">{f.engine}</td>
                      <td className="py-1.5 pr-3 text-slate-700 max-w-xs truncate">{f.prompt_text || f.prompt_id}</td>
                      <td className="py-1.5 pr-3 text-rose-600 max-w-md truncate">{f.error}</td>
                      <td className="py-1.5 text-slate-400 whitespace-nowrap">{f.attempts} tries</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </div>
  );
}

function ResearchPanel({
  clientId,
  candidates,
  onGenerated,
  onResolved,
  onReceipt,
}: {
  clientId: string;
  candidates: PromptCandidate[];
  onGenerated: () => void;
  onResolved: () => void;
  onReceipt: (receipt: ReceiptData) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editText, setEditText] = useState("");

  async function generate() {
    setBusy(true);
    setError(null);
    try {
      const res = await researchApi.generate(clientId, 20);
      const warnSuffix = res.warnings?.length ? ` · Note: ${res.warnings.join(" ")}` : "";
      onReceipt({
        clientId,
        kind: "DRAFT",
        title: "Research Agent Candidates Proposed",
        summary:
          (res.created === 0
            ? "No new candidates — everything proposed is already in the queue."
            : `Proposed ${res.created} candidate prompt(s) (${res.generator} / ${res.model}).`) + warnSuffix,
        tone: res.created > 0 ? "success" : "info",
        metrics: [
          { label: "Created", value: String(res.created) },
          { label: "Generator", value: res.generator },
          { label: "Model", value: res.model },
        ],
        notChanged: ["Nothing is tracked until you click Accept on a candidate."],
      });
      onGenerated();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Generation failed");
    } finally {
      setBusy(false);
    }
  }

  async function accept(candidate: PromptCandidate, text?: string) {
    setBusy(true);
    setError(null);
    try {
      const res = await researchApi.accept(clientId, candidate.id, text ? { text } : {});
      setEditingId(null);
      onReceipt({
        clientId,
        kind: "DO",
        title: "Candidate Prompt Accepted & Tracked",
        summary: `Now tracking: "${(text || candidate.text).slice(0, 90)}".`,
        tone: "success",
        changes: [{ label: "Tracked Prompts", created: 1 }],
        primaryLink: res.prompt_id ? { label: "Inspect Prompt", href: `/ops/prompts/${res.prompt_id}` } : undefined,
      });
      onResolved();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Accept failed");
    } finally {
      setBusy(false);
    }
  }

  async function reject(candidate: PromptCandidate) {
    setBusy(true);
    setError(null);
    try {
      await researchApi.reject(clientId, candidate.id);
      onReceipt({
        clientId,
        kind: "MARK",
        title: "Candidate Marked Rejected",
        summary: `Rejected candidate "${candidate.text.slice(0, 80)}" (preserved in history).`,
        tone: "info",
        changes: [{ label: "Candidate Status", before: "pending", after: "rejected" }],
      });
      onResolved();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Reject failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="bg-white border border-slate-200 rounded-xl shadow-sm p-5 space-y-4">
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <div>
          <h2 className="font-medium text-slate-900">Research agent</h2>
          <p className="text-xs text-slate-500 mt-0.5">
            Candidates come from your brand, competitors, personas and site content — nothing is tracked until you accept it.
          </p>
        </div>
        <ActionButton
          label={busy ? "Working…" : "Find Prompt Candidates"}
          kind="DRAFT"
          variant="primary"
          size="xs"
          busy={busy}
          icon={<Search className="w-3.5 h-3.5" />}
          whatThisDoes="Proposes up to 20 buyer-intent prompt candidates into the pending review queue."
          onPreview={() => researchApi.previewGenerate(clientId, 20)}
          onRun={generate}
        />
      </div>

      {error && <div className="text-sm text-rose-600 bg-rose-50 border border-rose-200 rounded-lg px-3 py-2">{error}</div>}

      {candidates.length === 0 ? (
        <div className="text-sm text-slate-400">No pending candidates. Run the agent to propose some.</div>
      ) : (
        <ul className="divide-y divide-slate-100">
          {candidates.map((c) => (
            <li key={c.id} className="py-3">
              {editingId === c.id ? (
                <div className="space-y-2">
                  <textarea
                    value={editText}
                    onChange={(e) => setEditText(e.target.value)}
                    rows={2}
                    className="w-full px-3 py-2 border border-slate-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-slate-900"
                  />
                  <div className="flex gap-2">
                    <button
                      onClick={() => void accept(c, editText.trim() || undefined)}
                      disabled={busy}
                      className="px-3 py-1.5 bg-slate-900 text-white rounded text-xs font-medium disabled:opacity-60"
                    >
                      Save &amp; track
                    </button>
                    <button
                      onClick={() => setEditingId(null)}
                      className="px-3 py-1.5 border border-slate-200 rounded text-xs text-slate-600 hover:bg-slate-50"
                    >
                      Cancel
                    </button>
                  </div>
                </div>
              ) : (
                <div className="flex items-start justify-between gap-4">
                  <div>
                    <div className="text-sm text-slate-800">{c.text}</div>
                    <div className="flex flex-wrap items-center gap-2 mt-1 text-xs text-slate-500">
                      <span className="capitalize px-1.5 py-0.5 rounded bg-slate-100 border border-slate-200">
                        {c.funnel_stage || "—"}
                      </span>
                      <span className="inline-flex items-center">
                        <Target className="w-3 h-3 text-emerald-500 mr-1" />
                        intent {c.lead_intent_score ?? "—"}
                      </span>
                      <span>{c.generator}</span>
                    </div>
                    {c.rationale && <div className="text-xs text-slate-400 mt-1">{c.rationale}</div>}
                  </div>
                  <div className="flex items-center gap-1.5 flex-shrink-0">
                    <button
                      onClick={() => void accept(c)}
                      disabled={busy}
                      title="Track as-is"
                      className="p-1.5 rounded bg-emerald-50 text-emerald-700 border border-emerald-200 hover:bg-emerald-100"
                    >
                      <Check className="w-4 h-4" />
                    </button>
                    <button
                      onClick={() => {
                        setEditingId(c.id);
                        setEditText(c.text);
                      }}
                      title="Edit then track"
                      className="p-1.5 rounded bg-slate-50 text-slate-600 border border-slate-200 hover:bg-slate-100"
                    >
                      <Pencil className="w-4 h-4" />
                    </button>
                    <button
                      onClick={() => void reject(c)}
                      disabled={busy}
                      title="Reject (keeps history)"
                      className="p-1.5 rounded bg-rose-50 text-rose-600 border border-rose-200 hover:bg-rose-100"
                    >
                      <X className="w-4 h-4" />
                    </button>
                  </div>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export default function PromptsPage() {
  const [clientId, setClientId] = useState<string | null>(null);
  const [prompts, setPrompts] = useState<PromptListItem[]>([]);
  const [candidates, setCandidates] = useState<PromptCandidate[]>([]);
  const [health, setHealth] = useState<CollectionHealth | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [receipt, setReceipt] = useState<ReceiptData | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [newText, setNewText] = useState("");
  const [newEngines, setNewEngines] = useState<EngineType[]>(["chatgpt", "gemini"]);
  const [enginesInitialized, setEnginesInitialized] = useState(false);
  const [saving, setSaving] = useState(false);
  const [collecting, setCollecting] = useState(false);
  const [checkingEngines, setCheckingEngines] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editText, setEditText] = useState("");
  const [showImport, setShowImport] = useState(false);
  const [csvText, setCsvText] = useState("");
  const [importing, setImporting] = useState(false);

  async function load(id?: string) {
    try {
      const cid = id ?? (await getDefaultClientId());
      if (!id) setClientId(cid);
      const [list, pending, h] = await Promise.all([
        promptsApi.list(cid),
        researchApi.candidates(cid, "pending"),
        collectionApi.health(cid, 7),
      ]);
      setPrompts(list);
      setCandidates(pending);
      setHealth(h);
      if (!enginesInitialized && h.configured_engines && h.configured_engines.length > 0) {
        setNewEngines(h.configured_engines);
        setEnginesInitialized(true);
      }
      setLoading(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load prompts");
      setLoading(false);
    }
  }

  useEffect(() => {
    void (async () => load())();
  }, []);

  async function onCreate(e: React.FormEvent) {
    e.preventDefault();
    if (!newText.trim() || newEngines.length === 0 || !clientId) return;
    setSaving(true);
    try {
      await promptsApi.create(clientId, { text: newText.trim(), engines: newEngines });
      setNewText("");
      setShowForm(false);
      await load(clientId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create prompt");
    } finally {
      setSaving(false);
    }
  }

  async function runEngineCheck() {
    if (!clientId) return;
    setCheckingEngines(true);
    setError(null);
    try {
      const res = await collectionApi.runEngineCheck(clientId);
      setReceipt({
        clientId,
        kind: "DO",
        title: "Engine Check Completed",
        summary: `${res.available_engines.length} engine(s) available (${res.available_engines.join(", ") || "none"}); ${res.unavailable_engines.length} unavailable.`,
        tone: res.available_engines.length > 0 ? "success" : "partial",
        metrics: [
          { label: "Available", value: String(res.available_engines.length) },
          { label: "Unavailable", value: String(res.unavailable_engines.length) },
          { label: "Est. Cost", value: `$${res.estimated_cost_usd.toFixed(4)}` },
        ],
        itemsTitle: "Probe results",
        items: res.results.map(
          (r) => `${r.engine}: ${r.status}${r.latency_ms != null ? ` (${r.latency_ms}ms)` : ""}${r.error ? ` — ${r.error.slice(0, 80)}` : ""}`,
        ),
      });
      await load(clientId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Engine check failed");
    } finally {
      setCheckingEngines(false);
    }
  }

  async function runNow(promptId?: string, mock = false) {
    if (!clientId) return;
    setCollecting(true);
    setError(null);
    try {
      const res = await collectionApi.runNow(clientId, promptId, mock);
      const enginesUsed = Array.from(new Set(res.answers.map((a) => a.engine)));
      setReceipt({
        title: mock ? "Simulated Collection Dispatched (-mock)" : "Live Engine Collection Dispatched",
        summary:
          res.scheduled > 0
            ? `Queued ${res.scheduled} ${mock ? "simulated " : ""}answer run(s) across ${enginesUsed.join(", ") || "configured engines"}.`
            : `No new runs queued (${res.already_scheduled} already scheduled today, ${res.skipped_cap} skipped by daily cap).`,
        tone: res.scheduled > 0 ? (mock ? "info" : "success") : "partial",
        timestamp: new Date().toLocaleTimeString(),
        metrics: [
          { label: "Mode", value: mock ? "Simulated (-mock)" : "Live API" },
          { label: "Scheduled", value: String(res.scheduled) },
          { label: "Already Ran", value: String(res.already_scheduled) },
          { label: "Skipped Cap", value: String(res.skipped_cap) },
          { label: "Engines", value: enginesUsed.join(", ") || "—" },
        ],
        itemsTitle: res.answers.length > 0 ? "Sample scheduled runs" : undefined,
        items: res.answers
          .slice(0, 5)
          .map((a) => `${a.engine} · run #${a.run_index} (id: ${a.answer_id.slice(0, 8)})`),
        primaryLink: promptId
          ? { label: "Inspect Prompt Answers", href: `/ops/prompts/${promptId}` }
          : undefined,
      });
      await load(clientId);
      setTimeout(() => void load(clientId), 2500);
      setTimeout(() => void load(clientId), 6000);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Run now failed");
    } finally {
      setCollecting(false);
    }
  }

  async function toggleActive(prompt: PromptListItem) {
    if (!clientId) return;
    const targetActive = !prompt.is_active;
    try {
      await promptsApi.update(clientId, prompt.id, { is_active: targetActive });
      await load(clientId);
      setReceipt({
        clientId,
        kind: "MARK",
        title: targetActive ? "Prompt Reactivated" : "Prompt Soft-Retired",
        summary: `${targetActive ? "Reactivated" : "Retired"} prompt "${prompt.text.slice(0, 70)}".`,
        tone: "info",
        changes: [{ label: "Status", before: prompt.is_active ? "Active" : "Retired", after: targetActive ? "Active" : "Retired" }],
        undo: {
          label: targetActive ? "Undo (Retire)" : "Undo (Reactivate)",
          onUndo: async () => {
            await promptsApi.update(clientId, prompt.id, { is_active: prompt.is_active });
            await load(clientId);
            setReceipt({
              clientId,
              kind: "MARK",
              title: "Prompt Status Reverted",
              summary: `Reverted "${prompt.text.slice(0, 70)}" back to ${prompt.is_active ? "Active" : "Retired"}.`,
              tone: "info",
            });
          },
        },
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Update failed");
    }
  }

  async function saveEdit(prompt: PromptListItem) {
    if (!clientId || !editText.trim()) return;
    try {
      await promptsApi.update(clientId, prompt.id, { text: editText.trim() });
      setEditingId(null);
      await load(clientId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Update failed");
    }
  }

  function toggleEngine(engine: EngineType) {
    setNewEngines((prev) => (prev.includes(engine) ? prev.filter((e) => e !== engine) : [...prev, engine]));
  }

  async function onImportCsv(e: React.FormEvent) {
    e.preventDefault();
    if (!clientId || !csvText.trim()) return;
    setImporting(true);
    setError(null);
    try {
      const res = await promptsApi.importCsv(clientId, csvText, newEngines);
      setReceipt({
        title: "CSV Prompt Import Completed",
        summary: `Processed bulk CSV upload: ${res.created} prompt(s) added, ${res.skipped_duplicates} duplicate(s), ${res.skipped_cap} skipped by cap.`,
        tone: res.created > 0 ? "success" : "partial",
        timestamp: new Date().toLocaleTimeString(),
        metrics: [
          { label: "Created", value: String(res.created) },
          { label: "Duplicates", value: String(res.skipped_duplicates) },
          { label: "Skipped Cap", value: String(res.skipped_cap) },
          { label: "Engines", value: (res.engines ?? newEngines).join(", ") },
        ],
        itemsTitle: (res.imported_sample?.length ?? 0) > 0 ? "Sample prompts created" : undefined,
        items: res.imported_sample,
      });
      setCsvText("");
      setShowImport(false);
      await load(clientId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "CSV import failed");
    } finally {
      setImporting(false);
    }
  }

  async function onExportCsv() {
    if (!clientId) return;
    try {
      const csv = await promptsApi.exportCsv(clientId);
      const lineCount = Math.max(0, csv.trim().split(/\r?\n/).length - 1);
      const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.setAttribute("download", "footnote-prompts.csv");
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      URL.revokeObjectURL(url);
      setReceipt({
        title: "CSV Export Downloaded",
        summary: `Exported ${lineCount} prompt row(s) to footnote-prompts.csv.`,
        tone: "info",
        timestamp: new Date().toLocaleTimeString(),
        metrics: [
          { label: "File", value: "footnote-prompts.csv" },
          { label: "Rows", value: String(lineCount) },
        ],
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "CSV export failed");
    }
  }

  const activeCount = prompts.filter((p) => p.is_active).length;

  return (
    <section id="prompts" className="space-y-6">
      <div className="flex justify-between items-end flex-wrap gap-3">
        <div>
          <h2 className="text-xl font-semibold tracking-tight text-slate-900">Prompts &amp; Collection Runs</h2>
          <p className="text-slate-600 text-sm mt-0.5">
            Buyer queries tracked daily across engines.
            <span className="ml-2 text-slate-400">
              {activeCount} active of {MAX_ACTIVE_PROMPTS}
            </span>
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={() => void onExportCsv()}
            className="flex items-center px-3 py-2 bg-white border border-slate-200 text-slate-700 rounded-lg hover:bg-slate-50 transition font-medium text-sm"
          >
            <Download className="w-4 h-4 mr-1.5" />
            Export CSV
          </button>
          <button
            onClick={() => setShowImport((v) => !v)}
            className="flex items-center px-3 py-2 bg-white border border-slate-200 text-slate-700 rounded-lg hover:bg-slate-50 transition font-medium text-sm"
          >
            <Upload className="w-4 h-4 mr-1.5" />
            Import CSV
          </button>
          <button
            onClick={() => setShowForm((v) => !v)}
            className="flex items-center px-4 py-2 bg-slate-900 text-white rounded-lg hover:bg-slate-800 transition font-medium text-sm shadow-sm"
          >
            <Plus className="w-4 h-4 mr-2" />
            New Prompt
          </button>
        </div>
      </div>

      {error && (
        <div className="text-sm text-rose-600 bg-rose-50 border border-rose-200 rounded-lg px-4 py-3">{error}</div>
      )}

      <div id="runs">
        <CollectionHealthPanel
          clientId={clientId}
          health={health}
          onEngineCheck={() => runEngineCheck()}
          onRunAll={() => runNow(undefined, false)}
          onSimulate={() => runNow(undefined, true)}
          running={collecting}
          checkingEngines={checkingEngines}
        />
      </div>
      <ActionReceipt receipt={receipt} onClose={() => setReceipt(null)} />

      {clientId && (
        <ResearchPanel
          clientId={clientId}
          candidates={candidates}
          onGenerated={() => void load(clientId)}
          onResolved={() => void load(clientId)}
          onReceipt={(r) => setReceipt(r)}
        />
      )}

      {showImport && (
        <form onSubmit={onImportCsv} className="bg-white border border-slate-200 rounded-xl shadow-sm p-6 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-slate-900">Import Prompts from CSV</h3>
            <span className="text-xs text-slate-400">Columns: prompt, kind, funnel_stage, lead_intent_score</span>
          </div>
          <textarea
            rows={5}
            required
            value={csvText}
            onChange={(e) => setCsvText(e.target.value)}
            placeholder={"Best B2B AEO platform,ai_prompt,consideration,85\nHow to track ChatGPT citations,ai_prompt,awareness,70"}
            className="w-full px-3 py-2 border border-slate-300 rounded-lg text-xs font-mono focus:outline-none focus:ring-2 focus:ring-slate-900"
          />
          <div className="flex items-center gap-2">
            <ActionButton
              label={importing ? "Importing…" : "Import CSV Rows"}
              kind="DO"
              variant="primary"
              size="xs"
              busy={importing}
              disabled={!csvText.trim() || !clientId}
              whatThisDoes="Parses pasted CSV rows, skips duplicates and cap overflows, and inserts active prompts."
              onPreview={clientId ? () => promptsApi.previewImportCsv(clientId, csvText, newEngines) : undefined}
              onRun={() =>
                onImportCsv({
                  preventDefault: () => {},
                } as React.FormEvent)
              }
            />
            <button
              type="button"
              onClick={() => setShowImport(false)}
              className="px-4 py-2 border border-slate-200 text-slate-600 rounded-lg text-sm"
            >
              Cancel
            </button>
          </div>
        </form>
      )}

      {showForm && (
        <form onSubmit={onCreate} className="bg-white border border-slate-200 rounded-xl shadow-sm p-6 space-y-4">
          <div>
            <label htmlFor="prompt-text" className="block text-sm font-medium text-slate-700 mb-1">
              Prompt text
            </label>
            <textarea
              id="prompt-text"
              value={newText}
              onChange={(e) => setNewText(e.target.value)}
              rows={2}
              required
              placeholder="e.g. What is the best project management tool for startups?"
              className="w-full px-3 py-2 border border-slate-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-slate-900"
            />
          </div>
          <div>
            <span className="block text-sm font-medium text-slate-700 mb-2">Engines</span>
            <div className="flex gap-2 flex-wrap">
              {ALL_ENGINES.map((engine) => (
                <button
                  key={engine}
                  type="button"
                  onClick={() => toggleEngine(engine)}
                  className={`px-2.5 py-1 rounded text-xs capitalize border transition ${
                    newEngines.includes(engine)
                      ? "bg-slate-900 text-white border-slate-900"
                      : "bg-white text-slate-600 border-slate-200 hover:bg-slate-50"
                  }`}
                >
                  {engine.replace("_", " ")}
                </button>
              ))}
            </div>
          </div>
          <div className="flex gap-3">
            <button
              type="submit"
              disabled={saving || !newText.trim() || newEngines.length === 0}
              className="px-4 py-2 bg-slate-900 text-white rounded-lg hover:bg-slate-800 transition font-medium text-sm disabled:opacity-60"
            >
              {saving ? "Creating…" : "Create prompt"}
            </button>
            <button
              type="button"
              onClick={() => setShowForm(false)}
              className="px-4 py-2 border border-slate-200 text-slate-600 rounded-lg hover:bg-slate-50 transition font-medium text-sm"
            >
              Cancel
            </button>
          </div>
        </form>
      )}

      <div className="bg-white border border-slate-200 rounded-xl shadow-sm overflow-hidden">
        <table className="w-full text-left text-sm">
          <thead className="bg-slate-50 border-b border-slate-200 text-slate-500">
            <tr>
              <th className="px-6 py-4 font-medium">Prompt Text</th>
              <th className="px-4 py-4 font-medium">Funnel</th>
              <th className="px-4 py-4 font-medium">Intent</th>
              <th className="px-4 py-4 font-medium">14d Visibility</th>
              <th className="px-4 py-4 font-medium">Engines</th>
              <th className="px-4 py-4 font-medium">Status</th>
              <th className="px-6 py-4 font-medium text-right">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {loading ? (
              <tr>
                <td colSpan={7} className="px-6 py-8 text-center text-slate-400">
                  Loading prompts…
                </td>
              </tr>
            ) : prompts.length === 0 ? (
              <tr>
                <td colSpan={7} className="px-6 py-8 text-center text-slate-400">
                  No prompts yet — add one or let the research agent propose candidates above.
                </td>
              </tr>
            ) : (
              prompts.map((p) => (
                <Fragment key={p.id}>
                  <tr className="hover:bg-slate-50/50 transition-colors">
                    <td className="px-6 py-4 font-medium text-slate-900 max-w-md">
                      <Link href={`/ops/prompts/${p.id}`} className="hover:text-emerald-700 hover:underline">
                        {p.text}
                      </Link>
                      {p.source?.startsWith("research") && (
                        <span className="ml-2 px-1.5 py-0.5 rounded text-[10px] uppercase tracking-wide bg-indigo-50 text-indigo-600 border border-indigo-200">
                          research
                        </span>
                      )}
                    </td>
                    <td className="px-4 py-4 capitalize text-slate-600">{p.funnel_stage || "—"}</td>
                    <td className="px-4 py-4">
                      <span className="inline-flex items-center text-slate-700">
                        <Target className="w-3.5 h-3.5 text-emerald-500 mr-1" />
                        {p.lead_intent_score ?? "—"}
                      </span>
                    </td>
                    <td className="px-4 py-4">
                      <Sparkline series={p.series} />
                    </td>
                    <td className="px-4 py-4">
                      <div className="flex gap-1.5 flex-wrap">
                        {p.engines.map((e) => {
                          const st = p.engine_status.find((s) => s.engine === e);
                          return (
                            <span
                              key={e}
                              className="px-2 py-0.5 bg-slate-100 text-slate-600 rounded text-xs capitalize border border-slate-200"
                              title={`${e}: ${st ? `${st.status} (${st.last_at ?? "never"})` : "no runs yet"}`}
                            >
                              <span className={`inline-block w-1.5 h-1.5 rounded-full mr-1 ${engineDot(st?.status)}`} />
                              {e.replace("_", " ")}
                            </span>
                          );
                        })}
                      </div>
                    </td>
                    <td className="px-4 py-4">
                      <span
                        className={`px-2.5 py-1 rounded-full text-xs font-medium ${
                          p.is_active
                            ? "bg-emerald-50 text-emerald-700 border border-emerald-200"
                            : "bg-slate-50 text-slate-600 border border-slate-200"
                        }`}
                      >
                        {p.is_active ? "Active" : "Retired"}
                      </span>
                    </td>
                    <td className="px-6 py-4 text-right whitespace-nowrap">
                      <button
                        onClick={() => void runNow(p.id)}
                        disabled={collecting || !p.is_active}
                        title="Collect this prompt now"
                        className="p-1.5 mr-1 rounded text-slate-400 hover:text-emerald-600 hover:bg-emerald-50 disabled:opacity-40"
                      >
                        <Play className="w-4 h-4" />
                      </button>
                      <button
                        onClick={() => {
                          setEditingId(p.id);
                          setEditText(p.text);
                        }}
                        title="Edit text"
                        className="p-1.5 mr-1 rounded text-slate-400 hover:text-slate-700 hover:bg-slate-100"
                      >
                        <Pencil className="w-4 h-4" />
                      </button>
                      <button
                        onClick={() => void toggleActive(p)}
                        title={p.is_active ? "Retire (keeps history)" : "Reactivate"}
                        className="p-1.5 rounded text-slate-400 hover:text-rose-600 hover:bg-rose-50"
                      >
                        <RotateCcw className="w-4 h-4" />
                      </button>
                    </td>
                  </tr>
                  {editingId === p.id && (
                    <tr className="bg-slate-50">
                      <td colSpan={7} className="px-6 py-3">
                        <div className="flex gap-2">
                          <input
                            value={editText}
                            onChange={(e) => setEditText(e.target.value)}
                            className="flex-1 px-3 py-1.5 border border-slate-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-slate-900"
                          />
                          <button
                            onClick={() => void saveEdit(p)}
                            className="px-3 py-1.5 bg-slate-900 text-white rounded-lg text-sm font-medium"
                          >
                            Save
                          </button>
                          <button
                            onClick={() => setEditingId(null)}
                            className="px-3 py-1.5 border border-slate-200 rounded-lg text-sm text-slate-600 bg-white"
                          >
                            Cancel
                          </button>
                        </div>
                      </td>
                    </tr>
                  )}
                </Fragment>
              ))
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}
