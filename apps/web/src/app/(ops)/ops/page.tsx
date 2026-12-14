"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  ClipboardCheck,
  FileDown,
  Globe,
  HelpCircle,
  Play,
  SlidersHorizontal,
  Trophy,
  Wrench,
} from "lucide-react";
import {
  CLIENT_CHANGED_EVENT,
  collectionApi,
  contentApi,
  fixApi,
  getSelectedClientId,
  reportsApi,
  setSelectedClientId,
  websites,
  type ClientSummary,
  type PipelineKanbanColumn,
  type UnifiedIssue,
  type WebsiteDashboard,
} from "../../../lib/api";
import ActionButton from "../../../components/ActionButton";
import ActionReceipt, {
  buildAutoCalibrateReceipt,
  makeReceiptId,
  type ReceiptData,
} from "../../../components/ActionReceipt";
import DemoBadge from "../../../components/DemoBadge";
import { formatDateTime, pct, severityDotClass, statusBadgeClass, statusLabel } from "../../../lib/ui";

export default function TodayPage() {
  const [list, setList] = useState<ClientSummary[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [dashboard, setDashboard] = useState<WebsiteDashboard | null>(null);
  const [issues, setIssues] = useState<UnifiedIssue[]>([]);
  const [columns, setColumns] = useState<PipelineKanbanColumn[]>([]);
  const [useSimulatedSetup, setUseSimulatedSetup] = useState(false);
  const [busyAction, setBusyAction] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [receipt, setReceipt] = useState<ReceiptData | null>(null);

  const loadWorkspace = useCallback(async (clientId: string) => {
    try {
      const [dash, issRes, pipeRes] = await Promise.all([
        websites.dashboard(clientId),
        fixApi.issues(clientId).catch(() => ({ client_id: clientId, total: 0, unresolved: 0, issues: [] })),
        contentApi.pipeline(clientId).catch(() => ({ columns: [] })),
      ]);
      setDashboard(dash);
      setIssues(issRes.issues);
      setColumns(pipeRes.columns);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load Today view");
    }
  }, []);

  useEffect(() => {
    let active = true;
    websites
      .list(true)
      .then(async (data) => {
        if (!active) return;
        setList(data);
        const stored = getSelectedClientId();
        const current =
          data.find((c) => c.id === stored)?.id ??
          data.find((c) => !c.is_demo)?.id ??
          data[0]?.id ??
          null;
        setSelected(current);
        if (current) {
          if (current !== stored) setSelectedClientId(current);
          await loadWorkspace(current);
        }
      })
      .catch((err) => {
        if (active) setError(err instanceof Error ? err.message : "Failed to load websites");
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    const onChanged = () => {
      const stored = getSelectedClientId();
      if (stored) {
        setSelected(stored);
        void loadWorkspace(stored);
      }
    };
    window.addEventListener(CLIENT_CHANGED_EVENT, onChanged);
    return () => {
      active = false;
      window.removeEventListener(CLIENT_CHANGED_EVENT, onChanged);
    };
  }, [loadWorkspace]);

  if (loading) {
    return (
      <div className="space-y-6 animate-pulse">
        <div className="h-24 rounded-2xl bg-slate-200/70" />
        <div className="h-28 rounded-2xl bg-slate-200/70" />
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <div className="h-60 rounded-xl bg-slate-200/70" />
          <div className="h-60 rounded-xl bg-slate-200/70" />
        </div>
      </div>
    );
  }

  if (list.length === 0) {
    return (
      <div className="space-y-6">
        <div className="flex items-center gap-2">
          <h1 className="text-3xl font-semibold tracking-tight text-slate-900">Today</h1>
          <Link href="/methodology" title="How Footnote works" className="text-slate-400 hover:text-slate-700">
            <HelpCircle className="w-4 h-4" />
          </Link>
        </div>
        <p className="text-sm text-slate-600">
          What needs your attention right now for the active website, and the single highest-value next action.
        </p>
        <div className="bg-white border border-slate-200 rounded-2xl p-12 text-center shadow-xs">
          <Globe className="w-10 h-10 text-sky-600 mx-auto mb-3" />
          <h2 className="text-lg font-semibold text-slate-900">Add your first website</h2>
          <p className="text-sm text-slate-500 mt-1 max-w-md mx-auto">
            Register a website to start tracking buyer prompts, diagnosing gaps, and proving AI citations.
          </p>
          <Link
            href="/ops/websites"
            className="inline-flex items-center mt-5 px-5 py-2.5 bg-slate-900 text-white rounded-xl font-semibold text-sm hover:bg-slate-800 transition"
          >
            Go to Websites <ArrowRight className="w-4 h-4 ml-2" />
          </Link>
        </div>
      </div>
    );
  }

  const client = list.find((c) => c.id === selected) ?? list[0];
  const kpis = dashboard?.kpis;
  const unresolvedIssues = issues.filter((i) =>
    ["open", "in_progress", "verified_published"].includes(i.status),
  );
  const top5Issues = unresolvedIssues.slice(0, 5);
  const doGap = unresolvedIssues.find((i) => i.source_type === "gap" && i.remediation_mode === "do");
  const wonGapsCount = issues.filter((i) => i.source_type === "gap" && i.status === "won").length;

  const cardsByStatus = (st: string) =>
    columns.find((c) => c.id === st)?.items ?? [];
  const createCount =
    cardsByStatus("idea").length +
    cardsByStatus("briefed").length +
    cardsByStatus("drafting").length;
  const pendingApprovalCards = [
    ...cardsByStatus("in_review"),
    ...cardsByStatus("client_review"),
  ];
  const publishedCount = cardsByStatus("published").length + cardsByStatus("refresh_needed").length;

  const missingSteps = dashboard?.setup.items.filter((i) => !i.done) ?? [];
  const setupProgress = dashboard?.setup.progress ?? client.setup_progress;
  const setupTotal = dashboard?.setup.total ?? client.setup_total;
  const setupIncomplete = setupProgress < setupTotal;
  const onlyMissingPublish =
    setupIncomplete && missingSteps.length === 1 && missingSteps[0].key === "publish_target";

  const loopStages = [
    {
      step: "1. Track",
      count: `${client.active_prompts} prompts`,
      sub: `${kpis?.runs_7d ?? 0} runs (7d)`,
      href: "/ops/visibility#prompts",
      done: client.active_prompts > 0,
    },
    {
      step: "2. Diagnose",
      count: `${unresolvedIssues.length} open issues`,
      sub: dashboard?.kpis.last_audit_score != null ? `Audit ${Math.round(dashboard.kpis.last_audit_score)}/100` : "Needs audit",
      href: "/ops/fix#issues",
      done: unresolvedIssues.length === 0 && dashboard?.kpis.last_audit_score != null,
    },
    {
      step: "3. Create",
      count: `${createCount} in draft`,
      sub: `${pendingApprovalCards.length} in review`,
      href: "/ops/content#pipeline",
      done: createCount > 0 || publishedCount > 0,
    },
    {
      step: "4. Publish",
      count: `${publishedCount} live`,
      sub: `${kpis?.pending_approvals ?? 0} awaiting approval`,
      href: "/ops/content#approvals",
      done: publishedCount > 0,
    },
    {
      step: "5. Prove",
      count: `${wonGapsCount} won gaps`,
      sub: `${pct(kpis?.visibility.value)} visibility`,
      href: "/ops/results#won-gaps",
      done: wonGapsCount > 0 || (kpis?.visibility.value ?? 0) > 0,
    },
  ];

  async function runCalibration() {
    setBusyAction(true);
    setError(null);
    try {
      const res = await websites.autoCalibrate(client.id, {
        target_prompts: 25,
        run_audit: true,
        run_mock_baseline: useSimulatedSetup,
      });
      setReceipt(buildAutoCalibrateReceipt(client.name, res));
      await loadWorkspace(client.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Website setup failed");
    } finally {
      setBusyAction(false);
    }
  }

  async function runCollectionNow() {
    setBusyAction(true);
    setError(null);
    try {
      const res = await collectionApi.runNow(client.id);
      setReceipt({
        id: makeReceiptId(`today-collect-${client.id}`),
        title: "Scheduled Collection Across Engines",
        summary: `Scheduled ${res.scheduled} answer run(s) (${res.enqueued} queued for processing).`,
        kind: "DO",
        tone: "success",
        clientId: client.id,
        metrics: [
          { label: "Scheduled", value: String(res.scheduled) },
          { label: "Skipped Cap", value: String(res.skipped_cap) },
        ],
        primaryLink: { label: "View Collection Health", href: "/ops/visibility#runs" },
      });
      await loadWorkspace(client.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Collection failed");
    } finally {
      setBusyAction(false);
    }
  }

  async function createBriefForGap(issue: UnifiedIssue) {
    setBusyAction(true);
    setError(null);
    try {
      const res = await fixApi.apply(client.id, issue.issue_key);
      setReceipt({
        id: makeReceiptId(`today-gap-brief-${issue.source_id}`),
        title: "Created Content Brief for Gap",
        summary: res.detail,
        kind: "DO",
        tone: "success",
        clientId: client.id,
        primaryLink: res.target_href ? { label: "Open Content Workspace", href: res.target_href } : undefined,
      });
      await loadWorkspace(client.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create brief");
    } finally {
      setBusyAction(false);
    }
  }

  async function exportDossier() {
    setBusyAction(true);
    setError(null);
    try {
      const rep = await reportsApi.generate(client.id, {
        title: `Executive Visibility Dossier — ${client.name}`,
        report_type: "visibility_audit",
      });
      await reportsApi.exportHtml(rep.id);
      setReceipt({
        id: makeReceiptId(`dossier-${client.id}`),
        title: "Executive Dossier Generated",
        summary: `Created dossier "${rep.title ?? client.name}" and opened HTML export.`,
        kind: "DO",
        tone: "success",
        clientId: client.id,
        primaryLink: { label: "Open Results & Memos", href: "/ops/results#memos" },
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Dossier generation failed");
    } finally {
      setBusyAction(false);
    }
  }

  function renderNextActionCard() {
    if (onlyMissingPublish) {
      return (
        <div className="bg-sky-50/70 border border-sky-200 rounded-2xl p-6 flex flex-col md:flex-row md:items-center justify-between gap-4">
          <div className="space-y-1">
            <div className="text-[11px] font-bold uppercase tracking-wider text-sky-700">Next Best Action</div>
            <h2 className="text-xl font-semibold text-slate-900">
              Setup {setupProgress}/{setupTotal}: connect a publishing target
            </h2>
            <p className="text-sm text-slate-600">
              What clicking this does: opens Step 7 of the guided setup stepper so you can connect WordPress, Ghost, Webflow, Shopify, or Edge Feeds.
            </p>
          </div>
          <Link
            href={`/ops/websites/${client.id}#step-publishing`}
            className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-slate-900 text-white text-sm font-semibold hover:bg-slate-800 shrink-0"
          >
            Connect publishing target <ArrowRight className="w-4 h-4" />
          </Link>
        </div>
      );
    }

    if (setupIncomplete) {
      return (
        <div className="bg-sky-50/70 border border-sky-200 rounded-2xl p-6 flex flex-col md:flex-row md:items-center justify-between gap-4">
          <div className="space-y-1">
            <div className="text-[11px] font-bold uppercase tracking-wider text-sky-700">Next Best Action</div>
            <h2 className="text-xl font-semibold text-slate-900">
              Setup {setupProgress}/{setupTotal}: finish calibrating {client.name}
            </h2>
            <p className="text-sm text-slate-600">
              Missing: {missingSteps.map((s) => s.label).join(", ") || "calibration steps"}. Preview lists exact rows created before running.
            </p>
          </div>
          <div className="flex items-center gap-2.5 shrink-0 flex-wrap">
            <ActionButton
              label="Set up this website"
              kind="DO"
              variant="primary"
              busy={busyAction}
              icon={<SlidersHorizontal className="w-4 h-4" />}
              whatThisDoes="Seeds missing brand profile, personas, buyer prompts, and runs a live site audit (optional simulated runs)."
              optionToggle={{
                label: "Use simulated demo runs (no live LLM API cost)",
                description: "Creates mock baseline answers for instant testing instead of calling external LLM APIs.",
                checked: useSimulatedSetup,
                onChange: setUseSimulatedSetup,
              }}
              onPreview={() =>
                websites.previewAutoCalibrate(client.id, {
                  target_prompts: 25,
                  run_audit: true,
                  run_mock_baseline: useSimulatedSetup,
                })
              }
              onRun={runCalibration}
            />
            <Link
              href={`/ops/websites/${client.id}`}
              className="px-4 py-2 rounded-xl border border-slate-300 bg-white hover:bg-slate-50 text-xs sm:text-sm font-medium text-slate-700"
            >
              Open 7-step setup
            </Link>
          </div>
        </div>
      );
    }

    if ((kpis?.failed_7d ?? 0) > 0) {
      return (
        <div className="bg-amber-50/70 border border-amber-200 rounded-2xl p-6 flex flex-col md:flex-row md:items-center justify-between gap-4">
          <div className="space-y-1">
            <div className="text-[11px] font-bold uppercase tracking-wider text-amber-800">Next Best Action</div>
            <h2 className="text-xl font-semibold text-slate-900">
              {kpis?.failed_7d} collection run(s) failed in the last 7 days: re-run collection
            </h2>
            <p className="text-sm text-slate-600">
              What clicking this does: schedules fresh answer runs across active engines so visibility rates remain complete.
            </p>
          </div>
          <ActionButton
            label="Re-run active prompts on AI engines"
            kind="DO"
            variant="primary"
            busy={busyAction}
            icon={<Play className="w-4 h-4" />}
            whatThisDoes="Schedules replacement collection jobs for active prompts."
            onPreview={() => collectionApi.previewRunNow(client.id)}
            onRun={runCollectionNow}
          />
        </div>
      );
    }

    if (doGap) {
      return (
        <div className="bg-sky-50/70 border border-sky-200 rounded-2xl p-6 flex flex-col md:flex-row md:items-center justify-between gap-4">
          <div className="space-y-1">
            <div className="text-[11px] font-bold uppercase tracking-wider text-sky-700">Next Best Action</div>
            <h2 className="text-xl font-semibold text-slate-900">
              {kpis?.open_gaps ?? 1} prompt gap(s) open: create a grounded brief for top gap
            </h2>
            <p className="text-sm text-slate-600">
              Target prompt: &ldquo;{doGap.what_wrong}&rdquo;. Creates 1 brief + pipeline item without publishing externally.
            </p>
          </div>
          <ActionButton
            label="Create brief for top gap"
            kind="DO"
            variant="primary"
            busy={busyAction}
            icon={<Wrench className="w-4 h-4" />}
            whatThisDoes="Creates a grounded content brief and moves the gap to in progress."
            onPreview={() => fixApi.previewApply(client.id, doGap.issue_key)}
            onRun={() => createBriefForGap(doGap)}
          />
        </div>
      );
    }

    if ((kpis?.pending_approvals ?? 0) > 0) {
      return (
        <div className="bg-sky-50/70 border border-sky-200 rounded-2xl p-6 flex flex-col md:flex-row md:items-center justify-between gap-4">
          <div className="space-y-1">
            <div className="text-[11px] font-bold uppercase tracking-wider text-sky-700">Next Best Action</div>
            <h2 className="text-xl font-semibold text-slate-900">
              {kpis?.pending_approvals} item(s) waiting on human approval
            </h2>
            <p className="text-sm text-slate-600">
              What clicking this does: opens Content → Approvals &amp; Pipeline to review briefs and signoff gates.
            </p>
          </div>
          <Link
            href="/ops/content#pipeline"
            className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-slate-900 text-white text-sm font-semibold hover:bg-slate-800 shrink-0"
          >
            Review approvals <ArrowRight className="w-4 h-4" />
          </Link>
        </div>
      );
    }

    return (
      <div className="bg-white border border-slate-200 rounded-2xl p-6 flex flex-col md:flex-row md:items-center justify-between gap-4 shadow-xs">
        <div className="space-y-1">
          <div className="text-[11px] font-bold uppercase tracking-wider text-emerald-700">Next Best Action</div>
          <h2 className="text-xl font-semibold text-slate-900">
            Workspace healthy ({setupProgress}/{setupTotal}) — collect fresh AI answers or export dossier
          </h2>
          <p className="text-sm text-slate-600">
            Run active prompts to refresh visibility proof or generate a client-ready HTML dossier.
          </p>
        </div>
        <div className="flex flex-wrap gap-2 shrink-0">
          <ActionButton
            label="Run active prompts"
            kind="DO"
            variant="primary"
            busy={busyAction}
            icon={<Play className="w-4 h-4" />}
            whatThisDoes="Schedules live collection runs for active prompts."
            onPreview={() => collectionApi.previewRunNow(client.id)}
            onRun={runCollectionNow}
          />
          <ActionButton
            label="Export HTML Dossier"
            kind="DO"
            variant="secondary"
            busy={busyAction}
            icon={<FileDown className="w-4 h-4" />}
            whatThisDoes="Generates and downloads an HTML executive dossier report."
            onRun={exportDossier}
          />
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6 w-full">
      {/* Page Header + Subtitle + ? Help */}
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <div className="flex items-center gap-2.5 flex-wrap">
            <h1 className="text-3xl font-semibold tracking-tight text-slate-900">Today — {client.name}</h1>
            <span className={`px-2.5 py-0.5 rounded-full text-xs font-medium border ${statusBadgeClass(client.derived_status)}`}>
              {statusLabel(client.derived_status)}
            </span>
            {client.is_demo && <DemoBadge />}
            <Link href="/methodology" title="How metrics & verification work" className="text-slate-400 hover:text-slate-700">
              <HelpCircle className="w-4 h-4" />
            </Link>
          </div>
          <p className="text-slate-600 mt-1">
            What needs your attention right now for the active website, and the single highest-value next action.
          </p>
        </div>
      </div>

      {error && (
        <div className="text-sm text-rose-700 bg-rose-50 border border-rose-200 rounded-xl px-4 py-3">{error}</div>
      )}
      <ActionReceipt receipt={receipt} onClose={() => setReceipt(null)} />

      {/* Horizontal 5-Stage Core Loop Tracker */}
      <section aria-label="Core loop progress tracker" className="grid grid-cols-2 sm:grid-cols-5 gap-3">
        {loopStages.map((stage) => (
          <Link
            key={stage.step}
            href={stage.href}
            title={`Click to open ${stage.step}`}
            className="bg-white border border-slate-200 hover:border-sky-300 rounded-xl p-4 transition flex flex-col justify-between"
          >
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-bold uppercase tracking-wider text-slate-500">{stage.step}</span>
              <CheckCircle2 className={`w-4 h-4 ${stage.done ? "text-emerald-600" : "text-slate-300"}`} />
            </div>
            <div className="mt-2">
              <div className="text-base font-semibold text-slate-900">{stage.count}</div>
              <div className="text-xs text-slate-500 mt-0.5">{stage.sub}</div>
            </div>
          </Link>
        ))}
      </section>

      {/* Single Recommended Next Action */}
      {renderNextActionCard()}

      {/* 4 Triage Snapshots */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Top 5 Open Issues */}
        <section className="bg-white border border-slate-200 rounded-xl shadow-xs overflow-hidden">
          <div className="px-5 py-4 border-b border-slate-100 flex items-center justify-between">
            <div>
              <h2 className="font-semibold text-slate-900">Top 5 Open Issues</h2>
              <p className="text-xs text-slate-500">Clicking an issue opens the Fix queue at that exact item.</p>
            </div>
            <Link href="/ops/fix" className="text-xs font-medium text-sky-700 hover:underline">
              All issues ({unresolvedIssues.length}) →
            </Link>
          </div>
          {top5Issues.length === 0 ? (
            <div className="p-6 text-sm text-emerald-700 flex items-center gap-2">
              <CheckCircle2 className="w-4 h-4" /> Zero unresolved issues in Fix queue.
            </div>
          ) : (
            <div className="divide-y divide-slate-100">
              {top5Issues.map((issue) => (
                <Link
                  key={issue.issue_key}
                  href={`/ops/fix#${encodeURIComponent(issue.issue_key)}`}
                  className="px-5 py-3.5 flex items-start gap-3 hover:bg-slate-50 transition"
                >
                  <span className={`w-2 h-2 rounded-full mt-2 shrink-0 ${severityDotClass(issue.severity)}`} />
                  <div className="min-w-0 flex-1">
                    <div className="text-sm font-medium text-slate-900 truncate">{issue.what_wrong}</div>
                    <div className="text-xs text-slate-500 truncate mt-0.5">{issue.why_matters}</div>
                  </div>
                  <span className="px-2 py-0.5 rounded border text-[10px] font-bold uppercase shrink-0 bg-slate-50 text-slate-700 border-slate-200">
                    {issue.remediation_mode === "do" ? "DO" : issue.remediation_mode === "draft" ? "DRAFT" : "INFO"}
                  </span>
                </Link>
              ))}
            </div>
          )}
        </section>

        {/* Pending Approvals */}
        <section className="bg-white border border-slate-200 rounded-xl shadow-xs overflow-hidden">
          <div className="px-5 py-4 border-b border-slate-100 flex items-center justify-between">
            <div>
              <h2 className="font-semibold text-slate-900">Pending Approvals</h2>
              <p className="text-xs text-slate-500">Clicking opens that item&apos;s workspace to verify claims &amp; approve.</p>
            </div>
            <Link href="/ops/content#pipeline" className="text-xs font-medium text-sky-700 hover:underline">
              Content pipeline →
            </Link>
          </div>
          {pendingApprovalCards.length === 0 ? (
            <div className="p-6 text-sm text-slate-500 flex items-center gap-2">
              <ClipboardCheck className="w-4 h-4 text-slate-400" /> No content drafts waiting for human review right now.
            </div>
          ) : (
            <div className="divide-y divide-slate-100">
              {pendingApprovalCards.slice(0, 5).map((card) => (
                <Link
                  key={card.id}
                  href={`/ops/content/${card.id}`}
                  className="px-5 py-3.5 flex items-center justify-between gap-3 hover:bg-slate-50 transition"
                >
                  <div className="min-w-0">
                    <div className="text-sm font-medium text-slate-900 truncate">{card.title}</div>
                    <div className="text-xs text-slate-500 mt-0.5 capitalize">{card.status.replace(/_/g, " ")}</div>
                  </div>
                  <ArrowRight className="w-4 h-4 text-slate-400 shrink-0" />
                </Link>
              ))}
            </div>
          )}
        </section>

        {/* Last Collection Result */}
        <section className="bg-white border border-slate-200 rounded-xl shadow-xs overflow-hidden">
          <div className="px-5 py-4 border-b border-slate-100 flex items-center justify-between">
            <div>
              <h2 className="font-semibold text-slate-900">Last Collection Result</h2>
              <p className="text-xs text-slate-500">Clicking opens Visibility → Collection Runs to inspect per-engine health.</p>
            </div>
            <Link href="/ops/visibility#runs" className="text-xs font-medium text-sky-700 hover:underline">
              Collection runs →
            </Link>
          </div>
          <Link href="/ops/visibility#runs" className="block p-5 hover:bg-slate-50/70 transition space-y-3">
            <div className="flex items-center justify-between text-sm">
              <span className="text-slate-600">Last completed answer collection</span>
              <span className="font-medium text-slate-900">{formatDateTime(kpis?.last_collection_at ?? null)}</span>
            </div>
            <div className="grid grid-cols-3 gap-3 text-xs">
              <div className="bg-slate-50 rounded-lg p-3">
                <div className="text-slate-500">Succeeded (7d)</div>
                <div className="text-base font-semibold text-emerald-700 mt-0.5">{kpis?.runs_7d ?? 0}</div>
              </div>
              <div className="bg-slate-50 rounded-lg p-3">
                <div className="text-slate-500">Failed (7d)</div>
                <div className={`text-base font-semibold mt-0.5 ${(kpis?.failed_7d ?? 0) > 0 ? "text-rose-700" : "text-slate-900"}`}>
                  {kpis?.failed_7d ?? 0}
                </div>
              </div>
              <div className="bg-slate-50 rounded-lg p-3">
                <div className="text-slate-500">Health Rate</div>
                <div className="text-base font-semibold text-slate-900 mt-0.5">{pct(kpis?.collection_health)}</div>
              </div>
            </div>
            {kpis?.failed_7d ? (
              <div className="text-xs text-amber-700 flex items-center gap-1.5">
                <AlertTriangle className="w-3.5 h-3.5" /> Failed runs are excluded from rates until re-collected.
              </div>
            ) : null}
          </Link>
        </section>

        {/* Recent Wins */}
        <section className="bg-white border border-slate-200 rounded-xl shadow-xs overflow-hidden">
          <div className="px-5 py-4 border-b border-slate-100 flex items-center justify-between">
            <div>
              <h2 className="font-semibold text-slate-900">Recent Wins</h2>
              <p className="text-xs text-slate-500">Clicking opens Results → Won Gaps Proof to inspect evidence.</p>
            </div>
            <Link href="/ops/results#won-gaps" className="text-xs font-medium text-sky-700 hover:underline">
              Full proof →
            </Link>
          </div>
          {!dashboard || dashboard.recent_wins.length === 0 ? (
            <div className="p-6 text-sm text-slate-500 flex items-center gap-2">
              <Trophy className="w-4 h-4 text-slate-400" />
              Wins appear automatically once later collection runs prove a gap closed or brand is cited.
            </div>
          ) : (
            <div className="divide-y divide-slate-100">
              {dashboard.recent_wins.map((w, idx) => (
                <Link
                  key={`${w.kind}-${idx}`}
                  href="/ops/results#won-gaps"
                  className="px-5 py-3.5 block hover:bg-slate-50 transition"
                >
                  <div className="text-sm font-medium text-slate-900">{w.title}</div>
                  <div className="text-xs text-slate-500 mt-0.5">{w.detail}</div>
                </Link>
              ))}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
