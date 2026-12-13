"use client";

import { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  ExternalLink,
  KeyRound,
  Link2,
  RefreshCw,
  ShieldAlert,
  Stethoscope,
  Unplug,
} from "lucide-react";
import {
  integrationsApi,
  searchAnalyticsApi,
  type GA4Diagnostic,
  type GooglePropertiesResponse,
  type IntegrationStatus,
  type SearchSyncResponse,
} from "@/lib/api";
import ActionButton from "@/components/ActionButton";
import ActionReceipt, { makeReceiptId, type ReceiptData } from "@/components/ActionReceipt";
import { formatDateTime } from "@/lib/ui";

interface Props {
  clientId: string;
  isDemo: boolean;
  onChanged?: () => void;
}

const AUTH_STATUS_STYLE: Record<string, string> = {
  connected: "bg-emerald-50 text-emerald-700 border-emerald-200",
  reconnect_required: "bg-amber-50 text-amber-800 border-amber-200",
  permission_denied: "bg-rose-50 text-rose-700 border-rose-200",
  error: "bg-rose-50 text-rose-700 border-rose-200",
  disconnected: "bg-slate-100 text-slate-600 border-slate-200",
};

function parseApiDiagnostic(err: unknown): { message: string; diagnostic?: GA4Diagnostic } {
  const msg = err instanceof Error ? err.message : "Request failed";
  try {
    const parsed = JSON.parse(msg);
    if (parsed && typeof parsed === "object" && typeof parsed.code === "string" && typeof parsed.title === "string") {
      return { message: String(parsed.reason || parsed.title), diagnostic: parsed as GA4Diagnostic };
    }
  } catch {
    // Plain error string
  }
  return { message: msg };
}

export default function GoogleConnectPanel({ clientId, isDemo, onChanged }: Props) {
  const [statuses, setStatuses] = useState<IntegrationStatus[]>([]);
  const [loading, setLoading] = useState(true);
  const [authTab, setAuthTab] = useState<"service_account" | "oauth">("service_account");
  const [saJson, setSaJson] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [propsData, setPropsData] = useState<GooglePropertiesResponse | null>(null);
  const [selectedGsc, setSelectedGsc] = useState("");
  const [selectedGa4, setSelectedGa4] = useState("");
  const [manualGa4Id, setManualGa4Id] = useState("");
  const [ga4Diag, setGa4Diag] = useState<GA4Diagnostic | null>(null);
  const [receipt, setReceipt] = useState<ReceiptData | null>(null);

  const loadStatus = useCallback(async () => {
    try {
      const list = await integrationsApi.getStatus(clientId);
      setStatuses(list);
      const gsc = list.find((s) => s.provider === "gsc");
      const ga4 = list.find((s) => s.provider === "ga4");
      if (gsc?.account_ref) setSelectedGsc(gsc.account_ref);
      if (ga4?.account_ref) {
        setSelectedGa4(ga4.account_ref);
        setManualGa4Id(ga4.account_ref);
      }
      if (ga4?.ga4_diagnostic) {
        setGa4Diag(ga4.ga4_diagnostic);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load Google integration status");
    } finally {
      setLoading(false);
    }
  }, [clientId]);

  useEffect(() => {
    void Promise.resolve().then(() => loadStatus());
  }, [loadStatus]);

  // Handle Google OAuth redirect return (?code=...&state=...)
  useEffect(() => {
    if (typeof window === "undefined") return;
    const params = new URLSearchParams(window.location.search);
    const code = params.get("code");
    const state = params.get("state");
    if (!code || !state || !state.startsWith(`${clientId}:`)) return;

    void (async () => {
      setBusy(true);
      setError(null);
      try {
        await integrationsApi.completeOAuth(clientId, {
          provider: "all",
          auth_code: code,
          redirect_uri: `${window.location.origin}/ops/websites/${clientId}`,
          state,
        });
        window.history.replaceState({}, "", `${window.location.pathname}#step-google`);
        await loadStatus();
        onChanged?.();
      } catch (err) {
        setError(err instanceof Error ? err.message : "OAuth callback failed");
      } finally {
        setBusy(false);
      }
    })();
  }, [clientId, loadStatus, onChanged]);

  const handleConnectServiceAccount = async (useEnv: boolean) => {
    setBusy(true);
    setError(null);
    setGa4Diag(null);
    try {
      const res = await integrationsApi.connectServiceAccount(clientId, {
        use_env: useEnv,
        service_account_json: useEnv ? undefined : saJson,
        providers: ["gsc", "ga4"],
      });
      setSaJson("");
      await loadStatus();
      setReceipt({
        id: makeReceiptId(`sa-connect-${clientId}`),
        clientId,
        kind: "DO",
        title: "Google Service Account Connected",
        summary: res.instructions,
        tone: "success",
        metrics: [
          { label: "Service Account", value: res.service_account_email },
          { label: "Providers", value: res.providers.join(", ").toUpperCase() },
        ],
      });
      onChanged?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save Service Account credentials");
    } finally {
      setBusy(false);
    }
  };

  const handleStartOAuth = async () => {
    setBusy(true);
    setError(null);
    try {
      const redirect = `${window.location.origin}/ops/websites/${clientId}`;
      const res = await integrationsApi.startOAuth(clientId, redirect);
      window.location.href = res.authorize_url;
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to start Google OAuth flow");
      setBusy(false);
    }
  };

  const handleListProperties = async () => {
    setBusy(true);
    setError(null);
    try {
      const res = await integrationsApi.listProperties(clientId, "all");
      setPropsData(res);
      if (res.gsc_properties.length > 0 && !selectedGsc) {
        setSelectedGsc(res.gsc_properties[0].site_url);
      }
      if (res.ga4_properties.length > 0 && !selectedGa4) {
        setSelectedGa4(res.ga4_properties[0].property_id);
        setManualGa4Id(res.ga4_properties[0].property_id);
      }
      setGa4Diag(res.ga4_diagnostic ?? null);
      await loadStatus();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to fetch accessible Google properties");
    } finally {
      setBusy(false);
    }
  };

  const buildReceiptFromSync = (title: string, res: SearchSyncResponse): ReceiptData => ({
    id: makeReceiptId(`sync-${clientId}`),
    clientId,
    kind: "DO",
    title,
    summary: `Synced ${res.total_rows_synced ?? 0} real row(s) (${res.date_from} to ${res.date_to}).`,
    tone: res.errors && res.errors.length > 0 ? "info" : "success",
    metrics: [
      { label: "Window", value: `${res.date_from} -> ${res.date_to}` },
      { label: "GSC Daily / Query", value: `${res.gsc_daily_rows ?? 0} / ${res.gsc_query_rows ?? 0}` },
      { label: "GA4 Rows", value: String(res.ga4_rows ?? 0) },
      { label: "Synthetic", value: String(Boolean(res.is_synthetic)) },
    ],
    notChanged: ["AI prompts, LLM answers, and published articles were untouched."],
  });

  const handleSelectProperty = async (provider: "gsc" | "ga4", overrideRef?: string) => {
    const accountRef = (overrideRef ?? (provider === "gsc" ? selectedGsc : selectedGa4)).trim();
    if (!accountRef) return;
    const gscItem = propsData?.gsc_properties.find((p) => p.site_url === accountRef);
    const ga4Item = propsData?.ga4_properties.find((p) => p.property_id === accountRef);
    const label = provider === "gsc" ? gscItem?.site_url || accountRef : ga4Item?.display_name || accountRef;

    setBusy(true);
    setError(null);
    if (provider === "ga4") setGa4Diag(null);
    try {
      const res = await integrationsApi.selectProperty(clientId, {
        provider,
        account_ref: accountRef,
        account_label: label,
        run_backfill: true,
        backfill_days: 90,
      });
      await loadStatus();
      if (res.backfill) {
        setReceipt(buildReceiptFromSync(`${provider.toUpperCase()} Connected & 90d Backfilled`, res.backfill));
      }
      onChanged?.();
    } catch (err) {
      const parsed = parseApiDiagnostic(err);
      if (provider === "ga4" && parsed.diagnostic) {
        setGa4Diag(parsed.diagnostic);
      } else {
        setError(parsed.message || `Failed to bind ${provider.toUpperCase()} property`);
      }
    } finally {
      setBusy(false);
    }
  };

  const handleDisconnect = async (provider: "gsc" | "ga4") => {
    setBusy(true);
    setError(null);
    if (provider === "ga4") setGa4Diag(null);
    try {
      await integrationsApi.disconnect(clientId, provider);
      await loadStatus();
      onChanged?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : `Failed to disconnect ${provider.toUpperCase()}`);
    } finally {
      setBusy(false);
    }
  };

  const gscStatus = statuses.find((s) => s.provider === "gsc");
  const ga4Status = statuses.find((s) => s.provider === "ga4");
  const saEmail = gscStatus?.service_account_email || ga4Status?.service_account_email;
  const envSaAvailable = Boolean(gscStatus?.env_service_account_available || ga4Status?.env_service_account_available);
  const oauthConfigured = Boolean(gscStatus?.oauth_configured || ga4Status?.oauth_configured);
  const hasAnyProperty = Boolean(
    (gscStatus?.account_ref && !gscStatus.is_synthetic) || (ga4Status?.account_ref && !ga4Status.is_synthetic),
  );
  const targetGa4Probe = manualGa4Id.trim() || selectedGa4.trim() || ga4Status?.account_ref || "";
  const activeDiag = ga4Diag || ga4Status?.ga4_diagnostic || propsData?.ga4_diagnostic || null;

  if (loading) {
    return <div className="text-xs text-slate-400">Checking Google Search Console & GA4 status…</div>;
  }

  return (
    <div className="space-y-4">
      <ActionReceipt receipt={receipt} onClose={() => setReceipt(null)} />

      {error && (
        <div className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-xs text-rose-800 flex items-start gap-2">
          <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
          <span>{error}</span>
        </div>
      )}

      {/* Integration Health Cards */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        {/* GSC Health Card */}
        <div className="p-4 rounded-xl border border-slate-200 bg-slate-50/70 space-y-2">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-semibold text-slate-900">Google Search Console (GSC)</span>
            <span
              className={`px-2 py-0.5 rounded-full text-[10px] font-semibold uppercase border ${
                AUTH_STATUS_STYLE[gscStatus?.auth_status || "disconnected"] || AUTH_STATUS_STYLE.disconnected
              }`}
            >
              {(gscStatus?.auth_status || "disconnected").replace("_", " ")}
            </span>
          </div>
          <div className="text-xs text-slate-600 space-y-1">
            <div>
              Property:{" "}
              <span className="font-mono text-slate-800">
                {gscStatus?.account_ref ? `${gscStatus.account_label || gscStatus.account_ref}` : "Not selected"}
              </span>
            </div>
            <div>
              Mode: <span className="font-medium">{gscStatus?.auth_mode || "none"}</span>
              {gscStatus?.last_synced_at && ` · Last sync ${formatDateTime(gscStatus.last_synced_at)}`}
            </div>
          </div>
          {gscStatus?.sync_error && (
            <div className="p-2 rounded bg-rose-50 border border-rose-200 text-[11px] text-rose-700 flex items-start gap-1.5">
              <ShieldAlert className="w-3.5 h-3.5 shrink-0 mt-0.5" />
              <span>{gscStatus.sync_error}</span>
            </div>
          )}
          {gscStatus?.account_ref && (
            <button
              type="button"
              disabled={busy}
              onClick={() => void handleDisconnect("gsc")}
              className="inline-flex items-center gap-1 text-[11px] text-slate-500 hover:text-rose-700"
            >
              <Unplug className="w-3 h-3" /> Disconnect
            </button>
          )}
        </div>

        {/* GA4 Health Card (Truly Optional) */}
        {(() => {
          const ga4IsConnected = Boolean(ga4Status?.account_ref && !ga4Status.is_synthetic && ga4Status.auth_status === "connected");
          const ga4BadgeText = ga4IsConnected
            ? "connected"
            : ga4Status?.auth_status && ga4Status.auth_status !== "disconnected" && ga4Status.account_ref
              ? ga4Status.auth_status.replace("_", " ")
              : "Not connected (optional)";
          const ga4BadgeClass = ga4IsConnected
            ? AUTH_STATUS_STYLE.connected
            : ga4Status?.auth_status && ga4Status.auth_status !== "disconnected" && ga4Status.account_ref
              ? AUTH_STATUS_STYLE[ga4Status.auth_status] || AUTH_STATUS_STYLE.error
              : "bg-slate-100 text-slate-600 border-slate-200";
          return (
            <div className="p-4 rounded-xl border border-slate-200 bg-slate-50/70 space-y-2">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-semibold text-slate-900">Google Analytics 4 (GA4)</span>
                <span className={`px-2 py-0.5 rounded-full text-[10px] font-semibold border ${ga4BadgeClass}`}>
                  {ga4BadgeText}
                </span>
              </div>
              <div className="text-xs text-slate-600 space-y-1">
                <div>
                  Property:{" "}
                  <span className="font-mono text-slate-800">
                    {ga4Status?.account_ref ? `${ga4Status.account_label || ga4Status.account_ref}` : "Not selected"}
                  </span>
                </div>
                <div>
                  Mode: <span className="font-medium">{ga4Status?.auth_mode || "none"}</span>
                  {ga4Status?.last_synced_at && ` · Last sync ${formatDateTime(ga4Status.last_synced_at)}`}
                </div>
                {!ga4IsConnected && (
                  <p className="text-[11px] text-slate-500 pt-0.5">
                    Optional: While GA4 is disconnected, <strong>AI referral sessions</strong> and{" "}
                    <strong>GA4 key-event conversions</strong> are omitted. Google Search Console clicks, impressions,
                    and queries still work normally.
                  </p>
                )}
              </div>
              {ga4Status?.sync_error && !activeDiag && (
                <div className="p-2 rounded bg-rose-50 border border-rose-200 text-[11px] text-rose-700 flex items-start gap-1.5">
                  <ShieldAlert className="w-3.5 h-3.5 shrink-0 mt-0.5" />
                  <span>{ga4Status.sync_error}</span>
                </div>
              )}
              <div className="flex items-center justify-between gap-2 pt-1">
                {ga4Status?.account_ref ? (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleDisconnect("ga4")}
                    className="inline-flex items-center gap-1 text-[11px] text-slate-500 hover:text-rose-700"
                  >
                    <Unplug className="w-3 h-3" /> Disconnect
                  </button>
                ) : (
                  <span />
                )}
                <ActionButton
                  label="Test GA4 Access"
                  kind="DO"
                  variant="secondary"
                  size="xs"
                  busy={busy}
                  icon={<Stethoscope className="w-3.5 h-3.5" />}
                  whatThisDoes="Runs up to 2 read-only GA4 diagnostic checks (Admin API + Data API :runReport) and explains any error."
                  onPreview={() => integrationsApi.previewTestGa4(clientId, targetGa4Probe || undefined)}
                  onRun={async () => {
                    setBusy(true);
                    setError(null);
                    try {
                      const res = await integrationsApi.testGa4(clientId, targetGa4Probe || undefined);
                      setGa4Diag(res.diagnosis ?? null);
                      await loadStatus();
                      setReceipt({
                        id: makeReceiptId(`ga4-test-${clientId}`),
                        clientId,
                        kind: "DO",
                        title: res.status === "passed" ? "GA4 Access Verified" : `GA4 Test Failed: ${res.diagnosis?.title || "Check failed"}`,
                        summary: res.diagnosis?.reason || `Verified ${res.property_id || "GA4"} across Admin API and Data API.`,
                        tone: res.status === "passed" ? "success" : "info",
                        metrics: res.checks.map((c) => ({
                          label: c.label,
                          value: `${c.status.toUpperCase()} — ${c.detail}`,
                        })),
                        notChanged: ["GSC sync, AI answers, and GA4 property settings were not modified."],
                      });
                    } catch (err) {
                      setError(err instanceof Error ? err.message : "Failed to run GA4 diagnostic");
                    } finally {
                      setBusy(false);
                    }
                  }}
                />
              </div>
            </div>
          );
        })()}
      </div>

      {/* Exact GA4 Diagnostic & Fix Card */}
      {activeDiag && (
        <div className="p-4 rounded-xl border border-amber-300 bg-amber-50/70 space-y-2 text-xs text-amber-950">
          <div className="flex items-center justify-between gap-2">
            <div className="font-semibold flex items-center gap-1.5">
              <ShieldAlert className="w-4 h-4 text-amber-700 shrink-0" />
              <span>GA4 Diagnosis: {activeDiag.title}</span>
            </div>
            <span className="px-2 py-0.5 rounded bg-amber-100 border border-amber-300 font-mono text-[10px]">
              {activeDiag.code}
            </span>
          </div>
          <p className="text-amber-900">{activeDiag.reason}</p>
          {activeDiag.service_account_email && (
            <div className="p-2 rounded bg-white/80 border border-amber-200 font-mono text-[11px] text-slate-800">
              Service Account Email (add as Viewer under GA4 Property access management):{" "}
              <strong>{activeDiag.service_account_email}</strong>
            </div>
          )}
          {activeDiag.fix_steps.length > 0 && (
            <ul className="list-disc pl-5 space-y-1 text-amber-900">
              {activeDiag.fix_steps.map((step, i) => (
                <li key={i}>{step}</li>
              ))}
            </ul>
          )}
          <div className="flex flex-wrap gap-3 pt-1">
            {activeDiag.action_url && (
              <a
                href={activeDiag.action_url}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-amber-900 text-white font-semibold hover:bg-amber-800"
              >
                Enable GA4 API in Google Cloud <ExternalLink className="w-3 h-3" />
              </a>
            )}
            {activeDiag.secondary_url && (
              <a
                href={activeDiag.secondary_url}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-white border border-amber-300 text-amber-900 font-medium hover:bg-amber-100"
              >
                Enable Analytics Admin API <ExternalLink className="w-3 h-3" />
              </a>
            )}
          </div>
        </div>
      )}

      {/* Credential Mode Selector */}
      <div className="rounded-xl border border-slate-200 p-4 space-y-4 bg-white">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
          <div className="flex gap-2">
            <button
              type="button"
              onClick={() => setAuthTab("service_account")}
              className={`px-3 py-1.5 rounded-lg text-xs font-semibold border ${
                authTab === "service_account"
                  ? "bg-slate-900 text-white border-slate-900"
                  : "bg-slate-50 text-slate-700 border-slate-200"
              }`}
            >
              Service Account (Recommended)
            </button>
            <button
              type="button"
              onClick={() => setAuthTab("oauth")}
              className={`px-3 py-1.5 rounded-lg text-xs font-semibold border ${
                authTab === "oauth"
                  ? "bg-slate-900 text-white border-slate-900"
                  : "bg-slate-50 text-slate-700 border-slate-200"
              }`}
            >
              OAuth 2.0 (Read-Only)
            </button>
          </div>
          {hasAnyProperty && (
            <ActionButton
              label="Sync Now (14d)"
              kind="DO"
              variant="secondary"
              size="xs"
              busy={busy}
              icon={<RefreshCw className={`w-3.5 h-3.5 ${busy ? "animate-spin" : ""}`} />}
              whatThisDoes="Fetches fresh Search Console & connected GA4 rows for the last 14 days (idempotent upserts, is_synthetic=false)."
              onPreview={() => searchAnalyticsApi.previewSyncNow(clientId, 14)}
              onRun={async () => {
                setBusy(true);
                try {
                  const res = await searchAnalyticsApi.syncNow(clientId, 14);
                  await loadStatus();
                  setReceipt(buildReceiptFromSync("Google Search & GA4 Sync Completed", res));
                  onChanged?.();
                } catch (err) {
                  setError(err instanceof Error ? err.message : "Sync failed");
                } finally {
                  setBusy(false);
                }
              }}
            />
          )}
        </div>

        {authTab === "service_account" ? (
          <div className="space-y-3 text-xs">
            <p className="text-slate-600">
              Add your Google Service Account email as a <strong>Restricted/Full user</strong> in Google Search Console
              and (optionally) a <strong>Viewer</strong> in Google Analytics 4. Credentials are encrypted with
              AES-256-GCM and never returned or committed to git.
            </p>
            {saEmail && (
              <div className="p-2.5 rounded-lg bg-emerald-50 border border-emerald-200 text-emerald-900 flex items-center gap-2">
                <CheckCircle2 className="w-4 h-4 text-emerald-700 shrink-0" />
                <span>
                  Service Account Email: <code className="font-mono font-semibold">{saEmail}</code>
                </span>
              </div>
            )}
            {envSaAvailable && (
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleConnectServiceAccount(true)}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-900 text-white font-semibold hover:bg-slate-800"
              >
                <KeyRound className="w-3.5 h-3.5" /> Use Configured Env Service Account
              </button>
            )}
            <div className="space-y-2">
              <label className="block font-medium text-slate-700">
                Or paste Google Service Account JSON key:
              </label>
              <textarea
                value={saJson}
                onChange={(e) => setSaJson(e.target.value)}
                rows={3}
                placeholder='{"type":"service_account","client_email":"...@...iam.gserviceaccount.com","private_key":"-----BEGIN PRIVATE KEY-----..."}'
                className="w-full rounded-lg border border-slate-200 px-3 py-2 font-mono text-[11px] focus:outline-none focus:ring-2 focus:ring-slate-900"
              />
              <button
                type="button"
                disabled={busy || !saJson.trim()}
                onClick={() => void handleConnectServiceAccount(false)}
                className="px-3 py-1.5 rounded-lg bg-slate-900 text-white font-semibold disabled:opacity-50"
              >
                Save Encrypted Service Account Key
              </button>
            </div>
          </div>
        ) : (
          <div className="space-y-3 text-xs">
            <div className="p-3 rounded-lg bg-amber-50 border border-amber-200 text-amber-900">
              <strong>Testing-mode expiry notice:</strong> Apps in Google OAuth &ldquo;Testing&rdquo; mode expire refresh
              tokens after <strong>7 days</strong>, requiring periodic <strong>Reconnect</strong>. For unattended daily
              syncs, publish the OAuth consent screen or use Service Account mode.
            </div>
            <p className="text-slate-600">
              Requests strictly read-only scopes:{" "}
              <code className="font-mono bg-slate-100 px-1 rounded">webmasters.readonly</code> and{" "}
              <code className="font-mono bg-slate-100 px-1 rounded">analytics.readonly</code>.
            </p>
            <button
              type="button"
              disabled={busy || !oauthConfigured}
              onClick={() => void handleStartOAuth()}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-blue-600 text-white font-semibold hover:bg-blue-700 disabled:opacity-50"
            >
              <Link2 className="w-3.5 h-3.5" />
              {gscStatus?.auth_status === "reconnect_required" || ga4Status?.auth_status === "reconnect_required"
                ? "Reconnect Google OAuth"
                : "Authorize Read-Only Google OAuth"}
            </button>
            {!oauthConfigured && (
              <p className="text-[11px] text-slate-500">
                Set <code>GOOGLE_OAUTH_CLIENT_ID</code> and <code>GOOGLE_OAUTH_CLIENT_SECRET</code> in your API{" "}
                <code>.env</code> to enable interactive OAuth.
              </p>
            )}
          </div>
        )}

        {/* Property Picker */}
        <div className="border-t border-slate-100 pt-3 space-y-3">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-semibold text-slate-800">Select Accessible Properties &amp; Backfill 90d</span>
            <button
              type="button"
              disabled={busy}
              onClick={() => void handleListProperties()}
              className="px-3 py-1.5 rounded-lg border border-slate-200 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              List Accessible Properties
            </button>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
            <div className="p-3 rounded-lg border border-slate-200 space-y-2">
              <label className="block font-medium text-slate-700">GSC Site Property (Required for Google step)</label>
              {propsData?.gsc_error && <p className="text-rose-600 text-[11px]">{propsData.gsc_error}</p>}
              {propsData && propsData.gsc_properties.length > 0 && (
                <select
                  value={selectedGsc}
                  onChange={(e) => setSelectedGsc(e.target.value)}
                  className="w-full rounded border border-slate-200 px-2 py-1.5"
                >
                  <option value="">Select GSC property…</option>
                  {propsData.gsc_properties.map((p) => (
                    <option key={p.site_url} value={p.site_url}>
                      {p.site_url} ({p.permission_level})
                    </option>
                  ))}
                </select>
              )}
              <input
                value={selectedGsc}
                onChange={(e) => setSelectedGsc(e.target.value)}
                placeholder="sc-domain:example.com or https://www.example.com/"
                className="w-full rounded border border-slate-200 px-2 py-1.5 font-mono text-[11px]"
              />
              <button
                type="button"
                disabled={busy || !selectedGsc.trim()}
                onClick={() => void handleSelectProperty("gsc")}
                className="px-3 py-1.5 rounded bg-slate-900 text-white font-semibold disabled:opacity-50"
              >
                Connect GSC &amp; Backfill 90d
              </button>
            </div>

            <div className="p-3 rounded-lg border border-slate-200 space-y-2">
              <label className="block font-medium text-slate-700">GA4 Property (Optional — numeric Property ID)</label>
              {propsData?.ga4_error && <p className="text-rose-600 text-[11px]">{propsData.ga4_error}</p>}
              {propsData && propsData.ga4_properties.length > 0 && (
                <select
                  value={selectedGa4}
                  onChange={(e) => {
                    setSelectedGa4(e.target.value);
                    setManualGa4Id(e.target.value);
                  }}
                  className="w-full rounded border border-slate-200 px-2 py-1.5"
                >
                  <option value="">Select GA4 property…</option>
                  {propsData.ga4_properties.map((p) => (
                    <option key={p.property_id} value={p.property_id}>
                      {p.display_name} ({p.property_id})
                    </option>
                  ))}
                </select>
              )}
              <input
                value={manualGa4Id}
                onChange={(e) => {
                  setManualGa4Id(e.target.value);
                  setSelectedGa4(e.target.value);
                }}
                placeholder="Numeric Property ID (e.g. 123456789 or properties/123456789, NOT G-...)"
                className="w-full rounded border border-slate-200 px-2 py-1.5 font-mono text-[11px]"
              />
              <button
                type="button"
                disabled={busy || !manualGa4Id.trim()}
                onClick={() => void handleSelectProperty("ga4", manualGa4Id)}
                className="px-3 py-1.5 rounded bg-slate-900 text-white font-semibold disabled:opacity-50"
              >
                Connect GA4 &amp; Backfill 90d
              </button>
            </div>
          </div>

          {isDemo && (
            <div className="pt-2 border-t border-dashed border-slate-200 flex items-center justify-between text-xs">
              <span className="text-slate-500">Demo workspace option (never shown on real sites):</span>
              <button
                type="button"
                disabled={busy}
                onClick={async () => {
                  setBusy(true);
                  try {
                    await integrationsApi.connectDemo(clientId);
                    await loadStatus();
                    onChanged?.();
                  } catch (err) {
                    setError(err instanceof Error ? err.message : "Failed to seed demo search data");
                  } finally {
                    setBusy(false);
                  }
                }}
                className="px-2.5 py-1 rounded border border-slate-200 text-slate-700 hover:bg-slate-50"
              >
                Seed Demo GSC/GA4
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
