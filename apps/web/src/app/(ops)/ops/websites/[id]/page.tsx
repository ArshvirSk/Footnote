"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import {
  ArrowLeft,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Circle,
  ExternalLink,
  HelpCircle,
  SlidersHorizontal,
} from "lucide-react";
import {
  integrationsApi,
  websites,
  type BrandProfile,
  type ClientSummary,
  type Competitor,
  type IntegrationStatus,
  type MemoryChunk,
  type Persona,
  type SetupResponse,
} from "../../../../../lib/api";
import ActionButton from "../../../../../components/ActionButton";
import ActionReceipt, {
  buildAutoCalibrateReceipt,
  consumePendingReceipt,
  makeReceiptId,
  type ReceiptData,
} from "../../../../../components/ActionReceipt";
import BrandMemoryPanel from "../../../../../components/BrandMemoryPanel";
import BrandProfileForm from "../../../../../components/BrandProfileForm";
import CompetitorsPanel from "../../../../../components/CompetitorsPanel";
import DemoBadge from "../../../../../components/DemoBadge";
import GoogleConnectPanel from "../../../../../components/GoogleConnectPanel";
import PersonasPanel from "../../../../../components/PersonasPanel";
import PublishTargetsPanel from "../../../../../components/PublishTargetsPanel";
import { formatDateTime, pct, statusBadgeClass, statusLabel } from "../../../../../lib/ui";

interface PageData {
  client: ClientSummary;
  setup: SetupResponse;
  profile: BrandProfile;
  memory: MemoryChunk[];
  competitors: Competitor[];
  personas: Persona[];
  googleIntegrations: IntegrationStatus[];
}

type StepKey =
  | "brand_profile"
  | "brand_memory"
  | "competitors"
  | "personas"
  | "prompts"
  | "audit"
  | "publishing"
  | "google";

export default function WebsiteSetupStepperPage() {
  const params = useParams<{ id: string }>();
  const clientId = params.id;
  const [data, setData] = useState<PageData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [calibrating, setCalibrating] = useState(false);
  const [useSimulated, setUseSimulated] = useState(false);
  const [receipt, setReceipt] = useState<ReceiptData | null>(null);
  const [showStepsWhenComplete, setShowStepsWhenComplete] = useState(false);
  const [openStep, setOpenStep] = useState<StepKey | null>(() =>
    typeof window !== "undefined" && (window.location.hash === "#step-google" || window.location.search.includes("code="))
      ? "google"
      : null
  );

  const load = useCallback(async () => {
    try {
      const list = await websites.list(true);
      const client = list.find((c) => c.id === clientId);
      if (!client) throw new Error("Website not found");
      const [setup, profile, memory, competitors, personas, googleIntegrations] = await Promise.all([
        websites.setup(clientId),
        websites.brandProfile.get(clientId),
        websites.brandMemory.list(clientId),
        websites.competitors.list(clientId),
        websites.personas.list(clientId),
        integrationsApi.getStatus(clientId).catch(() => []),
      ]);
      setData({ client, setup, profile, memory, competitors, personas, googleIntegrations });
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load website");
    } finally {
      setLoading(false);
    }
  }, [clientId]);

  useEffect(() => {
    let active = true;
    const pending = consumePendingReceipt(`website:${clientId}`);
    void Promise.resolve()
      .then(() => load())
      .then(() => {
        if (active && pending) setReceipt(pending);
      });
    return () => {
      active = false;
    };
  }, [clientId, load]);

  if (loading) return <div className="text-slate-400 text-sm">Loading website setup…</div>;
  if (error && !data) {
    return (
      <div className="space-y-4">
        <div className="text-sm text-rose-600 bg-rose-50 border border-rose-200 rounded-lg px-4 py-3">{error}</div>
        <Link href="/ops/websites" className="text-sm text-sky-700 hover:underline">
          Back to Websites
        </Link>
      </div>
    );
  }
  if (!data) return null;

  const { client, setup, profile, memory, competitors, personas, googleIntegrations } = data;
  const gscIntegration = googleIntegrations.find((g) => g.provider === "gsc");
  const ga4Integration = googleIntegrations.find((g) => g.provider === "ga4");
  const gscConnected = Boolean(
    gscIntegration?.account_ref && !gscIntegration.is_synthetic && gscIntegration.auth_status === "connected"
  );
  const ga4Connected = Boolean(
    ga4Integration?.account_ref && !ga4Integration.is_synthetic && ga4Integration.auth_status === "connected"
  );
  const googleConnected = gscConnected;
  const isComplete = setup.progress >= setup.total;

  const findChecklistDone = (needle: string) =>
    setup.items.find((i) => i.key.includes(needle))?.done ?? false;

  const stepperSteps: {
    key: StepKey;
    id: string;
    num: number;
    title: string;
    why: string;
    done: boolean;
    summary: string;
  }[] = [
    {
      key: "brand_profile",
      id: "step-brand",
      num: 1,
      title: "Brand Profile & Positioning",
      why: "Defines canonical brand positioning, proof points, and banned claims for all content and citation parsers.",
      done: Boolean(profile.positioning || profile.voice || findChecklistDone("brand")),
      summary: profile.positioning ? profile.positioning.slice(0, 90) : "Not configured yet",
    },
    {
      key: "brand_memory",
      id: "step-memory",
      num: 2,
      title: "Brand Memory & Grounding Chunks",
      why: "Stores verified product docs and URLs so content drafts never hallucinate claims.",
      done: memory.length > 0 || findChecklistDone("memory"),
      summary: `${memory.length} grounded chunk(s)`,
    },
    {
      key: "competitors",
      id: "step-competitors",
      num: 3,
      title: "Tracked Competitors",
      why: "Measures Share of Voice and detects prompts where rivals win citations instead of your domain.",
      done: competitors.length > 0 || findChecklistDone("competitor"),
      summary: `${competitors.length} competitor(s) tracked`,
    },
    {
      key: "personas",
      id: "step-personas",
      num: 4,
      title: "Buyer Personas",
      why: "Shapes tracked prompts and content drafts around real ICP buyer roles.",
      done: personas.length > 0 || findChecklistDone("persona"),
      summary: `${personas.length} persona(s) defined`,
    },
    {
      key: "prompts",
      id: "step-prompts",
      num: 5,
      title: "Tracked Buyer Prompts",
      why: "Sets up the monitored question set collected across ChatGPT, Gemini, Perplexity, and Claude.",
      done: client.active_prompts >= 5 || findChecklistDone("prompt"),
      summary: `${client.active_prompts} active prompt(s)`,
    },
    {
      key: "audit",
      id: "step-audit",
      num: 6,
      title: "Technical Site Audit",
      why: "Verifies JSON-LD schema, AI crawler access (robots.txt), sitemap, meta tags, and /llms.txt readiness.",
      done: findChecklistDone("audit"),
      summary: client.open_issues > 0 ? `${client.open_issues} open issue(s)` : "Latest crawl checked",
    },
    {
      key: "publishing",
      id: "step-publishing",
      num: 7,
      title: "Publishing Targets",
      why: "Connects CMS destinations (WordPress, Ghost, Webflow, Shopify, Feeds) for approved one-click publishing.",
      done: findChecklistDone("publish"),
      summary: findChecklistDone("publish") ? "Target connected" : "No publishing target connected yet",
    },
    {
      key: "google",
      id: "step-google",
      num: 8,
      title: "Connect Google (Search Console & GA4)",
      why: "Measures real organic clicks, impressions, top queries, and optional AI referral sessions (never synthetic on real websites).",
      done: googleConnected,
      summary: gscConnected
        ? `GSC: ${gscIntegration?.account_label || gscIntegration?.account_ref} · GA4: ${
            ga4Connected ? ga4Integration?.account_label || ga4Integration?.account_ref : "Not connected (optional)"
          }`
        : "Not connected (optional telemetry)",
    },
  ];

  const expandedList = !isComplete || showStepsWhenComplete;

  return (
    <div className="space-y-6 w-full">
      <Link href="/ops/websites" className="inline-flex items-center text-sm text-slate-500 hover:text-slate-800">
        <ArrowLeft className="w-4 h-4 mr-1" /> All websites
      </Link>

      {/* Header with single unified "Set up this website" action */}
      <div className="flex items-start justify-between gap-4 flex-wrap">
        <div>
          <div className="flex items-center gap-2.5 flex-wrap">
            <h1 className="text-3xl font-semibold tracking-tight text-slate-900">{client.name}</h1>
            <span className={`px-2.5 py-1 rounded-full text-xs font-medium border ${statusBadgeClass(client.derived_status)}`}>
              {statusLabel(client.derived_status)}
            </span>
            {client.is_demo && <DemoBadge />}
            <Link href="/methodology" title="How website setup & calibration work" className="text-slate-400 hover:text-slate-700">
              <HelpCircle className="w-4 h-4" />
            </Link>
          </div>
          <p className="text-slate-600 mt-1 flex items-center gap-2 text-sm">
            <span>Guided 7-step workspace setup for {client.primary_domain} — completes brand grounding, prompts, audit, and CMS targets.</span>
            <a
              href={`https://${client.primary_domain}`}
              target="_blank"
              rel="noopener noreferrer"
              className="text-slate-400 hover:text-slate-700"
              aria-label="Open live site"
            >
              <ExternalLink className="w-3.5 h-3.5" />
            </a>
          </p>
        </div>

        <ActionButton
          label={calibrating ? "Setting up website…" : "Set up this website"}
          kind="DO"
          variant="primary"
          size="sm"
          busy={calibrating}
          icon={<SlidersHorizontal className="w-4 h-4" />}
          whatThisDoes="Runs missing setup steps in one guided flow (profile, personas, 25 prompts, site audit, optional simulated baseline)."
          optionToggle={
            client.is_demo
              ? {
                  label: "Include simulated data (run mock baseline answers without live LLM API cost)",
                  description: "Useful for evaluating dashboards before enabling paid engine keys.",
                  checked: useSimulated,
                  onChange: setUseSimulated,
                }
              : undefined
          }
          onPreview={() =>
            websites.previewAutoCalibrate(clientId, {
              target_prompts: 25,
              run_audit: true,
              run_mock_baseline: client.is_demo ? useSimulated : false,
            })
          }
          onRun={async () => {
            setCalibrating(true);
            setError(null);
            try {
              const res = await websites.autoCalibrate(clientId, {
                target_prompts: 25,
                run_audit: true,
                run_mock_baseline: client.is_demo ? useSimulated : false,
              });
              setReceipt(buildAutoCalibrateReceipt(client.name, res));
              await load();
            } catch (err) {
              setError(err instanceof Error ? err.message : "Website setup failed");
            } finally {
              setCalibrating(false);
            }
          }}
        />
      </div>

      <ActionReceipt receipt={receipt} onClose={() => setReceipt(null)} />
      {error && (
        <div className="text-sm text-rose-600 bg-rose-50 border border-rose-200 rounded-lg px-4 py-3">{error}</div>
      )}

      {/* Telemetry summary strip */}
      <div className="grid grid-cols-2 md:grid-cols-5 gap-4">
        <div className="bg-white border border-slate-200 rounded-xl p-4">
          <div className="text-xs text-slate-500">Setup Progress</div>
          <div className="text-xl font-semibold text-slate-900 mt-1">{setup.progress}/{setup.total}</div>
        </div>
        <div className="bg-white border border-slate-200 rounded-xl p-4">
          <div className="text-xs text-slate-500">Last Collection</div>
          <div className="text-sm font-medium text-slate-900 mt-1">{formatDateTime(client.last_collection_at)}</div>
        </div>
        <div className="bg-white border border-slate-200 rounded-xl p-4">
          <div className="text-xs text-slate-500">Visibility 7d</div>
          <div className="text-xl font-semibold text-slate-900 mt-1">{pct(client.visibility_pct)}</div>
        </div>
        <div className="bg-white border border-slate-200 rounded-xl p-4">
          <div className="text-xs text-slate-500">Open Issues</div>
          <div className="text-xl font-semibold text-slate-900 mt-1">{client.open_issues}</div>
        </div>
        <div className="bg-white border border-slate-200 rounded-xl p-4">
          <div className="text-xs text-slate-500">Pending Approvals</div>
          <div className="text-xl font-semibold text-slate-900 mt-1">{client.pending_approvals}</div>
        </div>
      </div>

      {/* Collapsed Summary Banner when 7/7 Complete */}
      {isComplete && (
        <div className="bg-emerald-50/70 border border-emerald-200 rounded-2xl p-5 flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-start gap-3">
            <CheckCircle2 className="w-5 h-5 text-emerald-600 shrink-0 mt-0.5" />
            <div>
              <h2 className="text-base font-semibold text-slate-900">
                Website Configuration Summary ({setup.progress}/{setup.total} Ready)
              </h2>
              <p className="text-xs text-slate-600 mt-0.5">
                All 7 onboarding steps are complete. Expand steps anytime to edit brand memory, competitors, personas, or publishing targets.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setShowStepsWhenComplete((v) => !v)}
            className="px-3.5 py-2 rounded-xl bg-white border border-emerald-300 text-xs font-semibold text-emerald-900 hover:bg-emerald-50"
          >
            {showStepsWhenComplete ? "Collapse setup steps" : "Expand steps to edit"}
          </button>
        </div>
      )}

      {/* 7-Step Guided Stepper (inline drawers, zero tabs) */}
      {expandedList && (
        <div className="space-y-3">
          {stepperSteps.map((step) => {
            const isOpen = openStep === step.key;
            return (
              <section
                key={step.key}
                id={step.id}
                className="bg-white border border-slate-200 rounded-xl overflow-hidden shadow-xs"
              >
                <button
                  type="button"
                  onClick={() => setOpenStep(isOpen ? null : step.key)}
                  className="w-full px-5 py-4 flex items-center justify-between gap-4 text-left hover:bg-slate-50/70 transition"
                >
                  <div className="flex items-start gap-3 min-w-0">
                    {step.done ? (
                      <CheckCircle2 className="w-5 h-5 text-emerald-600 shrink-0 mt-0.5" />
                    ) : (
                      <Circle className="w-5 h-5 text-slate-300 shrink-0 mt-0.5" />
                    )}
                    <div className="min-w-0">
                      <div className="flex items-center gap-2 flex-wrap">
                        <span className="text-xs font-bold uppercase tracking-wider text-slate-400">
                          Step {step.num}
                        </span>
                        <h3 className="text-sm font-semibold text-slate-900">{step.title}</h3>
                        <span
                          className={`px-2 py-0.5 rounded-full text-[10px] font-semibold uppercase border ${
                            step.done
                              ? "bg-emerald-50 text-emerald-700 border-emerald-200"
                              : "bg-amber-50 text-amber-700 border-amber-200"
                          }`}
                        >
                          {step.done ? "Ready" : "Needs setup"}
                        </span>
                      </div>
                      <p className="text-xs text-slate-500 mt-0.5 truncate">{step.summary}</p>
                    </div>
                  </div>
                  {isOpen ? (
                    <ChevronDown className="w-4 h-4 text-slate-500 shrink-0" />
                  ) : (
                    <ChevronRight className="w-4 h-4 text-slate-400 shrink-0" />
                  )}
                </button>

                {isOpen && (
                  <div className="px-5 pb-6 pt-2 border-t border-slate-100 space-y-4">
                    <p className="text-xs text-slate-600 bg-slate-50 border border-slate-200 rounded-lg px-3 py-2">
                      <strong>Why this matters:</strong> {step.why}
                    </p>

                    {step.key === "brand_profile" && (
                      <BrandProfileForm
                        key={profile.updated_at ?? clientId}
                        clientId={clientId}
                        profile={profile}
                        onSaved={(updated) => {
                          setData((prev) => (prev ? { ...prev, profile: updated } : prev));
                          setReceipt({
                            id: makeReceiptId(`step-profile-${clientId}`),
                            title: "Brand Profile Saved",
                            summary: "Canonical voice, positioning, and entity guardrails updated.",
                            kind: "DO",
                            tone: "success",
                            clientId,
                          });
                          void load();
                        }}
                      />
                    )}

                    {step.key === "brand_memory" && (
                      <BrandMemoryPanel
                        clientId={clientId}
                        chunks={memory}
                        onChanged={async () => {
                          const chunks = await websites.brandMemory.list(clientId);
                          setData((prev) => (prev ? { ...prev, memory: chunks } : prev));
                          void load();
                        }}
                      />
                    )}

                    {step.key === "competitors" && (
                      <CompetitorsPanel
                        clientId={clientId}
                        competitors={competitors}
                        onChanged={async () => {
                          const next = await websites.competitors.list(clientId);
                          setData((prev) => (prev ? { ...prev, competitors: next } : prev));
                          void load();
                        }}
                      />
                    )}

                    {step.key === "personas" && (
                      <PersonasPanel
                        clientId={clientId}
                        personas={personas}
                        onChanged={async () => {
                          const next = await websites.personas.list(clientId);
                          setData((prev) => (prev ? { ...prev, personas: next } : prev));
                          void load();
                        }}
                      />
                    )}

                    {step.key === "prompts" && (
                      <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
                        <span className="text-slate-600">
                          {client.active_prompts} active buyer query prompt(s) tracked for {client.name}.
                        </span>
                        <Link
                          href="/ops/visibility#prompts"
                          className="px-4 py-2 rounded-xl bg-slate-900 text-white text-xs font-semibold hover:bg-slate-800"
                        >
                          Manage prompts &amp; research in Visibility →
                        </Link>
                      </div>
                    )}

                    {step.key === "audit" && (
                      <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
                        <span className="text-slate-600">
                          Run or inspect site crawl, schema validation, robots.txt, and /llms.txt in Fix.
                        </span>
                        <Link
                          href="/ops/fix#crawl"
                          className="px-4 py-2 rounded-xl bg-slate-900 text-white text-xs font-semibold hover:bg-slate-800"
                        >
                          Open Fix &amp; Site Audit →
                        </Link>
                      </div>
                    )}

                    {step.key === "publishing" && <PublishTargetsPanel clientId={clientId} />}
                    {step.key === "google" && (
                      <GoogleConnectPanel
                        clientId={clientId}
                        isDemo={Boolean(client.is_demo)}
                        onChanged={() => {
                          void load();
                        }}
                      />
                    )}
                  </div>
                )}
              </section>
            );
          })}
        </div>
      )}
    </div>
  );
}
