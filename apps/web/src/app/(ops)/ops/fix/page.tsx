"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Bot, Download, Globe, HelpCircle, Play, RefreshCw } from "lucide-react";
import {
  audits,
  clients,
  edgeApi,
  getDefaultClientId,
  getSelectedClientId,
  setSelectedClientId,
  type Audit,
  type AuditDetail,
  type AuditRerunResponse,
  type AuditSpeed,
  type BotTelemetryResponse,
  type Client,
  type RobotsBotRule,
} from "../../../../lib/api";
import ActionButton from "../../../../components/ActionButton";
import ActionReceipt, { buildAuditReceipt, makeReceiptId, type ReceiptData } from "../../../../components/ActionReceipt";
import IssuesQueue from "../../../../components/IssuesQueue";

function scoreColor(score: number | null): string {
  if (score === null) return "text-slate-400";
  if (score >= 80) return "text-emerald-600";
  if (score >= 50) return "text-amber-600";
  return "text-rose-600";
}

export default function FixPage() {
  const [clientList, setClientList] = useState<Client[]>([]);
  const [clientId, setClientId] = useState<string | null>(null);
  const [history, setHistory] = useState<Audit[]>([]);
  const [detail, setDetail] = useState<AuditDetail | null>(null);
  const [rerunDiff, setRerunDiff] = useState<AuditRerunResponse | null>(null);
  const [botTelemetry, setBotTelemetry] = useState<BotTelemetryResponse | null>(null);
  const [llmsPreview, setLlmsPreview] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [rerunning, setRerunning] = useState(false);
  const [briefBusy, setBriefBusy] = useState(false);
  const [receipt, setReceipt] = useState<ReceiptData | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refreshAuditData = useCallback(async (id: string) => {
    const [list, telemetry, llms] = await Promise.all([
      audits.list(id),
      edgeApi.botTelemetry(id, 30).catch(() => null),
      edgeApi.llmsTxt(id).catch(() => null),
    ]);
    setHistory(list);
    setBotTelemetry(telemetry);
    setLlmsPreview(llms?.content ?? null);
    if (list.length > 0 && list[0].finished_at) {
      setDetail(await audits.get(id, list[0].id));
    } else {
      setDetail(null);
    }
  }, []);

  useEffect(() => {
    void (async () => {
      try {
        const list = await clients.list();
        setClientList(list);
        const id = getSelectedClientId() ?? (await getDefaultClientId());
        setClientId(id);
        await refreshAuditData(id);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load fix workspace");
      } finally {
        setLoading(false);
      }
    })();
  }, [refreshAuditData]);

  async function switchClient(id: string) {
    setSelectedClientId(id);
    setClientId(id);
    setDetail(null);
    setRerunDiff(null);
    setError(null);
    try {
      await refreshAuditData(id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to switch website");
    }
  }

  async function runAudit() {
    if (!clientId) return;
    setRunning(true);
    setError(null);
    setRerunDiff(null);
    try {
      const result = await audits.start(clientId);
      setDetail(result);
      setHistory(await audits.list(clientId));
      setReceipt(buildAuditReceipt("Live Site Audit Completed", result));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Site audit failed");
    } finally {
      setRunning(false);
    }
  }

  async function verifyAllFixes() {
    if (!clientId || !detail) return;
    setRerunning(true);
    setError(null);
    try {
      const result = await audits.rerun(clientId, detail.id);
      setDetail(result.audit);
      setRerunDiff(result);
      setHistory(await audits.list(clientId));
      setReceipt({
        ...buildAuditReceipt("Full Site Re-Run Verification Complete", result.audit),
        steps: [
          { label: "Verified Fixed", status: "created", detail: `${result.fixed.length} rule(s) passed.` },
          { label: "Still Present", status: result.still_present.length > 0 ? "skipped" : "done", detail: `${result.still_present.length} remaining.` },
          { label: "Regressed", status: result.regressed.length > 0 ? "failed" : "done", detail: `${result.regressed.length} regressed.` },
        ],
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Re-run failed");
    } finally {
      setRerunning(false);
    }
  }

  async function downloadDevBrief() {
    if (!clientId || !detail) return;
    setBriefBusy(true);
    setError(null);
    try {
      const brief = await audits.brief(clientId, detail.id);
      const blob = new Blob([brief.markdown], { type: "text/markdown;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = brief.filename;
      link.click();
      URL.revokeObjectURL(url);
      setReceipt({
        id: makeReceiptId(`brief-${detail.id}`),
        title: "Full Developer Brief Downloaded",
        summary: `Exported ${brief.filename}. Origin website files remain untouched until the client developer applies these fixes.`,
        kind: "DRAFT",
        tone: "info",
        clientId,
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to download dev brief");
    } finally {
      setBriefBusy(false);
    }
  }

  const robotsRules = detail?.summary.robots_rules as RobotsBotRule[] | undefined;
  const speed = detail?.summary.speed as AuditSpeed | undefined;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-3xl font-semibold tracking-tight text-slate-900">Fix</h1>
            <Link
              href="/methodology"
              title="How audits, gap proof, and AI visibility verification work"
              className="text-slate-400 hover:text-slate-700"
            >
              <HelpCircle className="w-4 h-4" />
            </Link>
          </div>
          <p className="text-slate-600 mt-1">
            Prioritized remediation queue unifying technical audit findings, visibility gaps, failed runs, stale content, and integrations.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          {clientList.length > 1 && (
            <select
              value={clientId ?? ""}
              onChange={(e) => void switchClient(e.target.value)}
              aria-label="Select website"
              className="px-3 py-2 border border-slate-300 rounded-lg text-sm bg-white"
            >
              {clientList.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name} ({c.primary_domain})
                </option>
              ))}
            </select>
          )}
          {detail && (
            <ActionButton
              label={briefBusy ? "Building brief…" : "Download full dev brief"}
              kind="DRAFT"
              variant="secondary"
              size="sm"
              busy={briefBusy}
              icon={<Download className="w-4 h-4" />}
              whatThisDoes="Downloads a Markdown engineering brief combining all open audit findings."
              onRun={downloadDevBrief}
            />
          )}
          {detail && (
            <ActionButton
              label={rerunning ? "Verifying…" : "Re-run Full Site Audit"}
              kind="DO"
              variant="secondary"
              size="sm"
              busy={rerunning}
              disabled={running || !clientId}
              icon={<RefreshCw className="w-4 h-4" />}
              whatThisDoes="Re-crawls up to 20 pages and diffs every rule against the previous audit."
              onPreview={clientId && detail ? () => audits.previewRerun(clientId, detail.id) : undefined}
              onRun={verifyAllFixes}
            />
          )}
          <ActionButton
            label={running ? "Auditing…" : "Run Live Site Audit"}
            kind="DO"
            variant="primary"
            size="sm"
            busy={running}
            disabled={rerunning || !clientId}
            icon={<Play className="w-4 h-4" />}
            whatThisDoes="Crawls the homepage, robots.txt, sitemap, /llms.txt, JSON-LD, and mobile PageSpeed."
            onPreview={clientId ? () => audits.previewStart(clientId) : undefined}
            onRun={runAudit}
          />
        </div>
      </div>

      {/* Section Jump Bar (flat page, zero nested tabs) */}
      <nav aria-label="Fix page sections" className="sticky top-14 z-10 bg-slate-50/95 backdrop-blur-xs py-2 border-y border-slate-200 flex flex-wrap gap-3 text-xs font-medium text-slate-600">
        <a href="#issues" className="hover:text-slate-900">Prioritized Issues</a>
        <span className="text-slate-300">|</span>
        <a href="#crawl" className="hover:text-slate-900">Site Crawl &amp; Speed</a>
        <span className="text-slate-300">|</span>
        <a href="#edge" className="hover:text-slate-900">AI Crawlers &amp; llms.txt</a>
        <span className="text-slate-300">|</span>
        <a href="#history" className="hover:text-slate-900">Audit History &amp; Pages</a>
      </nav>

      {error && (
        <div className="text-sm text-rose-600 bg-rose-50 border border-rose-200 rounded-lg px-4 py-3">{error}</div>
      )}
      <ActionReceipt receipt={receipt} onClose={() => setReceipt(null)} />

      {rerunDiff && (
        <div className="bg-white border border-slate-200 rounded-xl p-4 text-xs flex flex-wrap gap-3">
          <span className="px-2.5 py-1 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200">
            {rerunDiff.fixed.length} verified fixed
          </span>
          <span className="px-2.5 py-1 rounded-full bg-amber-50 text-amber-700 border border-amber-200">
            {rerunDiff.still_present.length} still present
          </span>
          <span className="px-2.5 py-1 rounded-full bg-rose-50 text-rose-700 border border-rose-200">
            {rerunDiff.regressed.length} regressed
          </span>
        </div>
      )}

      {/* Section 1: Unified Prioritized Issues Queue */}
      <section id="issues" className="space-y-3">
        <div>
          <h2 className="text-lg font-semibold text-slate-900">Prioritized Issues</h2>
          <p className="text-xs text-slate-500">
            Sorted by visibility impact. Platform fixes execute immediately (DO), client-site changes generate developer briefs (DRAFT), and status updates require explicit reasons (MARK).
          </p>
        </div>
        <IssuesQueue clientId={clientId} />
      </section>

      {/* Section 2: Site Crawl & Mobile PageSpeed */}
      <section id="crawl" className="space-y-3 pt-4 border-t border-slate-200">
        <h2 className="text-lg font-semibold text-slate-900">Site Crawl &amp; Mobile PageSpeed</h2>
        {loading ? (
          <div className="text-sm text-slate-400">Loading crawl metrics…</div>
        ) : !detail ? (
          <div className="bg-white border border-slate-200 rounded-xl p-8 text-center text-sm text-slate-400">
            <Globe className="w-7 h-7 mx-auto mb-2 text-slate-300" />
            No completed site audit yet. Click &ldquo;Run Live Site Audit&rdquo; above to crawl this website.
          </div>
        ) : (
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
            <div className="bg-white border border-slate-200 rounded-xl p-5">
              <div className="text-xs text-slate-500">AEO Readiness Score</div>
              <div className={`text-4xl font-semibold mt-1 ${scoreColor(detail.score)}`}>
                {detail.score !== null ? Math.round(detail.score) : "—"}
                <span className="text-base text-slate-400 font-normal">/100</span>
              </div>
              <div className="mt-3 text-xs text-slate-500 space-y-1">
                <div>Host: {String(detail.summary.host ?? "—")}</div>
                <div>Pages crawled: {String(detail.summary.pages_crawled ?? 0)}</div>
                <div>Sitemap URLs: {String(detail.summary.sitemap_urls ?? 0)}</div>
              </div>
            </div>

            <div className="lg:col-span-2 bg-white border border-slate-200 rounded-xl p-5 space-y-3">
              <div className="text-sm font-medium text-slate-900">Mobile PageSpeed Insights</div>
              {!speed ? (
                <p className="text-xs text-slate-400">Re-run audit to populate PageSpeed data.</p>
              ) : speed.status === "not_configured" ? (
                <p className="text-xs text-slate-600">
                  Not configured — set <code className="bg-slate-100 px-1 rounded">PAGESPEED_API_KEY</code> on the API server to include Lighthouse metrics.
                </p>
              ) : speed.status === "error" ? (
                <p className="text-xs text-rose-600">PageSpeed unavailable: {speed.reason ?? "error"}</p>
              ) : (
                <div className="grid grid-cols-3 gap-3 text-xs">
                  <div className="bg-slate-50 rounded-lg p-3">
                    <div className="text-slate-500">Performance</div>
                    <div className="text-sm font-semibold text-slate-900 mt-0.5">{speed.performance_score ?? "—"}/100</div>
                  </div>
                  <div className="bg-slate-50 rounded-lg p-3">
                    <div className="text-slate-500">LCP</div>
                    <div className="text-sm font-semibold text-slate-900 mt-0.5">
                      {speed.lcp_ms != null ? `${(speed.lcp_ms / 1000).toFixed(1)}s` : "—"}
                    </div>
                  </div>
                  <div className="bg-slate-50 rounded-lg p-3">
                    <div className="text-slate-500">CLS</div>
                    <div className="text-sm font-semibold text-slate-900 mt-0.5">{speed.cls ?? "—"}</div>
                  </div>
                </div>
              )}
            </div>
          </div>
        )}
      </section>

      {/* Section 3: AI Crawlers & llms.txt */}
      <section id="edge" className="space-y-3 pt-4 border-t border-slate-200">
        <div className="flex items-center gap-2">
          <Bot className="w-4 h-4 text-slate-500" />
          <h2 className="text-lg font-semibold text-slate-900">AI Crawlers &amp; llms.txt</h2>
        </div>
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-3">
            <div className="text-sm font-medium text-slate-900">robots.txt AI Bot Access</div>
            {!robotsRules || robotsRules.length === 0 ? (
              <p className="text-xs text-slate-400">No parsed crawler rules in the latest audit.</p>
            ) : (
              <div className="space-y-1.5 text-xs">
                {robotsRules.map((r) => (
                  <div key={r.bot} className="flex items-center justify-between py-1 border-b border-slate-50">
                    <span className="font-medium text-slate-800">{r.bot}</span>
                    <span className={r.allowed ? "text-emerald-700 font-medium" : "text-rose-700 font-medium"}>
                      {r.allowed ? "Allowed" : "Blocked"} ({r.group})
                    </span>
                  </div>
                ))}
              </div>
            )}
            <div className="pt-2 border-t border-slate-100 text-xs text-slate-500">
              Edge 30d crawler telemetry: {botTelemetry?.total_hits ?? 0} hit(s)
            </div>
          </div>

          <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-3">
            <div className="flex items-center justify-between">
              <div className="text-sm font-medium text-slate-900">Generated llms.txt Preview</div>
              {llmsPreview && (
                <button
                  type="button"
                  onClick={() => {
                    const blob = new Blob([llmsPreview], { type: "text/plain;charset=utf-8" });
                    const url = URL.createObjectURL(blob);
                    const link = document.createElement("a");
                    link.href = url;
                    link.download = "llms.txt";
                    link.click();
                    URL.revokeObjectURL(url);
                  }}
                  className="text-xs text-sky-700 hover:underline font-medium"
                >
                  Download llms.txt (DRAFT)
                </button>
              )}
            </div>
            <pre className="text-xs font-mono bg-slate-50 border border-slate-100 rounded-lg p-3 max-h-56 overflow-auto whitespace-pre-wrap">
              {llmsPreview || "Add brand positioning and publish content to generate /llms.txt."}
            </pre>
          </div>
        </div>
      </section>

      {/* Section 4: History & Crawled Pages */}
      <section id="history" className="space-y-3 pt-4 border-t border-slate-200">
        <h2 className="text-lg font-semibold text-slate-900">Audit History &amp; Crawled Pages</h2>
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          <div className="bg-white border border-slate-200 rounded-xl overflow-hidden">
            <div className="px-5 py-3 border-b border-slate-100 text-sm font-medium text-slate-900">Recent Audits</div>
            <div className="divide-y divide-slate-100">
              {history.length === 0 ? (
                <div className="p-5 text-xs text-slate-400">No audit runs recorded.</div>
              ) : (
                history.map((a) => (
                  <button
                    key={a.id}
                    type="button"
                    onClick={async () => {
                      if (!clientId) return;
                      setDetail(await audits.get(clientId, a.id));
                    }}
                    className="w-full px-5 py-2.5 flex justify-between items-center text-left text-xs hover:bg-slate-50"
                  >
                    <span className="text-slate-600">
                      {a.started_at ? new Date(a.started_at).toLocaleString() : "—"}
                    </span>
                    <span className={`font-semibold ${scoreColor(a.score)}`}>
                      {a.score !== null ? `${Math.round(a.score)}/100` : "running"}
                    </span>
                  </button>
                ))
              )}
            </div>
          </div>

          <div className="bg-white border border-slate-200 rounded-xl overflow-hidden">
            <div className="px-5 py-3 border-b border-slate-100 text-sm font-medium text-slate-900">
              Crawled Pages ({detail?.pages.length ?? 0})
            </div>
            <div className="divide-y divide-slate-100 max-h-64 overflow-auto">
              {!detail || detail.pages.length === 0 ? (
                <div className="p-5 text-xs text-slate-400">No crawled pages.</div>
              ) : (
                detail.pages.map((p) => (
                  <div key={p.url} className="px-5 py-2.5 text-xs">
                    <div className="flex justify-between gap-2">
                      <span className="font-medium text-slate-800 truncate">{p.title || p.url}</span>
                      <span className={p.status_code === 200 ? "text-emerald-600" : "text-rose-600"}>
                        {p.status_code ?? "—"}
                      </span>
                    </div>
                    <div className="text-slate-400 truncate">{p.url}</div>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      </section>
    </div>
  );
}
