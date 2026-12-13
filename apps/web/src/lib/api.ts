/**
 * Typed API client for the Footnote backend.
 *
 * - Base URL: NEXT_PUBLIC_API_URL (default http://localhost:8000)
 * - Auth: httpOnly, SameSite=Lax (Secure in prod) access + rotating refresh cookies
 * - CSRF: double-submit `X-CSRF-Token` header sourced from `footnote_csrf` cookie on mutations
 * - Automatic single-flight `/auth/refresh` on 401 before redirecting to /login
 */

const API_BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

const LEGACY_TOKEN_KEY = "footnote_token";
const CSRF_COOKIE_NAME = "footnote_csrf";

let cachedUser: Me | null = null;
let refreshPromise: Promise<boolean> | null = null;

export function getCachedUser(): Me | null {
  return cachedUser;
}

export function setCachedUser(user: Me | null): void {
  cachedUser = user;
}

export function clearToken(): void {
  cachedUser = null;
  if (typeof window !== "undefined") {
    try {
      window.localStorage.removeItem(LEGACY_TOKEN_KEY);
    } catch {
      // ignore storage errors
    }
  }
}

export function getCsrfToken(): string | null {
  if (typeof document === "undefined") return null;
  const prefix = `${CSRF_COOKIE_NAME}=`;
  for (const part of document.cookie.split(";")) {
    const trimmed = part.trim();
    if (trimmed.startsWith(prefix)) {
      return decodeURIComponent(trimmed.slice(prefix.length));
    }
  }
  return null;
}

export async function logout(redirectTo = "/login"): Promise<void> {
  try {
    const csrf = getCsrfToken();
    await fetch(`${API_BASE}/api/v1/auth/logout`, {
      method: "POST",
      credentials: "include",
      headers: csrf ? { "X-CSRF-Token": csrf } : undefined,
    });
  } catch {
    // ignore network failure during logout
  }
  clearToken();
  if (typeof window !== "undefined") {
    window.location.href = redirectTo;
  }
}

export type EngineType = "chatgpt" | "gemini" | "perplexity" | "claude" | "grok" | "google_aio";
export type ActionKind = "DO" | "DRAFT" | "MARK";

export interface ActionPreviewPayload {
  dry_run: boolean;
  action_key: string;
  title: string;
  kind: ActionKind;
  summary: string;
  what_will_happen: string[];
  what_will_not_change: string[];
  counts: Record<string, number | string>;
  estimated_api_calls: number;
  estimated_cost_usd: number;
  cost_is_estimate?: boolean;
  estimated_seconds: number;
  publishes_externally: boolean;
  publish_target_detail?: string | null;
  reversible: boolean;
  reversibility_note: string;
  warnings?: string[];
  unavailable_engines?: string[];
}

export interface ClientActivityItem {
  id: string;
  at: string;
  actor: string;
  kind: ActionKind;
  title: string;
  summary: string;
  status: string;
  cost_usd: number | null;
  tokens: number | null;
  href: string | null;
  source: string;
}

export interface Client {
  id: string;
  name: string;
  primary_domain: string;
  country?: string;
  language?: string;
  city?: string | null;
  currency?: string;
  status: string;
  is_demo: boolean;
}

export interface ChecklistItem {
  key: string;
  label: string;
  why: string;
  done: boolean;
  detail: string;
  href: string;
}

/** Website row enriched with derived status + list facts. */
export interface ClientSummary extends Client {
  derived_status: string;
  setup_progress: number;
  setup_total: number;
  checklist: ChecklistItem[];
  last_collection_at: string | null;
  visibility_pct: number | null;
  open_issues: number;
  pending_approvals: number;
  active_prompts: number;
}

/** A rate plus its raw numerator/denominator (sample size) and prior window. */
export interface Metric {
  value: number | null;
  current: number;
  base: number;
  prior_value: number | null;
  prior_current: number | null;
  prior_base: number | null;
  formula: string;
}

export interface DashboardKpis {
  visibility: Metric;
  mention_rate: Metric;
  linked_rate: Metric;
  citation_share: Metric;
  share_of_voice: Metric;
  open_gaps: number;
  pending_approvals: number;
  runs_7d: number;
  failed_7d: number;
  collection_health: number | null;
  last_collection_at: string | null;
  last_audit_score: number | null;
  last_audit_at: string | null;
  data_source: string;
  engine_providers_configured: string[];
}

export interface AttentionItem {
  severity: string;
  kind: string;
  title: string;
  detail: string;
  href: string;
}

export interface WinItem {
  kind: string;
  title: string;
  detail: string;
  at: string | null;
}

export interface SetupResponse {
  client_id: string;
  status: string;
  progress: number;
  total: number;
  items: ChecklistItem[];
}

export interface WebsiteDashboard {
  client_id: string;
  client_name: string;
  status: string;
  setup: SetupResponse;
  kpis: DashboardKpis;
  needs_attention: AttentionItem[];
  recent_wins: WinItem[];
  correlation_note: string;
}

export interface BrandProfile {
  client_id?: string;
  voice: string | null;
  positioning: string | null;
  products: { name: string; category?: string }[];
  icp: { summary?: string; segments?: string[] };
  proof_points: { claim: string; source?: string }[];
  banned_claims: string[];
  theme_html: string | null;
  theme_css: string | null;
  aliases: string[];
  updated_at?: string | null;
}

export interface MemoryChunk {
  id: string;
  source: string;
  title: string | null;
  preview: string;
  created_at: string | null;
}

export interface Competitor {
  id: string;
  name: string;
  domain: string | null;
  aliases: string[];
}

export interface Persona {
  id: string;
  name: string;
  description: string | null;
}

export interface Prompt {
  id: string;
  client_id: string;
  text: string;
  kind: string;
  funnel_stage: string | null;
  lead_intent_score: number | null;
  engines: EngineType[];
  source: string | null;
  is_active: boolean;
}

export interface Gap {
  id: string;
  client_id: string;
  prompt_id: string | null;
  prompt_text: string | null;
  gap_type: "slipped" | "competitor_cited" | string;
  details: Record<string, unknown>;
  status: "open" | "in_progress" | "verified_published" | "won" | "dismissed" | string;
  detected_at: string | null;
  ignore_reason?: string | null;
  manual_override?: boolean;
  manual_override_reason?: string | null;
  verification_result?: "verified_fixed" | "still_present" | "regressed" | null;
  verification_detail?: string | null;
  verification_checked_at?: string | null;
}

// ──── Milestone 2: prompts, collection, research, tracking ────

export interface PromptSeriesPoint {
  day: string;
  runs: number;
  mentioned: number;
}

export interface EngineRunStatus {
  engine: EngineType;
  status: string; // queued | running | succeeded | failed | none
  last_at: string | null;
}

export interface PromptListItem extends Prompt {
  created_at: string | null;
  retired_at: string | null;
  persona_id: string | null;
  last_run_at: string | null;
  series: PromptSeriesPoint[];
  engine_status: EngineRunStatus[];
}

export interface PromptCandidate {
  id: string;
  text: string;
  kind: string;
  funnel_stage: string | null;
  lead_intent_score: number | null;
  persona_id: string | null;
  rationale: string | null;
  generator: string;
  model: string | null;
  status: string;
  created_at: string;
  resolved_at: string | null;
  accepted_prompt_id: string | null;
}

export interface GenerateResponse {
  generator: string;
  model: string;
  created: number;
  warnings: string[];
  candidates: PromptCandidate[];
}

export interface EngineHealth {
  engine: EngineType;
  scheduled: number;
  succeeded: number;
  failed: number;
  queued: number;
}

export interface FailedRun {
  answer_id: string;
  prompt_id: string;
  prompt_text: string | null;
  engine: EngineType;
  run_index: number;
  day: string | null;
  attempts: number;
  error: string | null;
  collected_at: string | null;
}

export interface CollectionHealth {
  client_id: string;
  days: number;
  scheduled: number;
  succeeded: number;
  failed: number;
  queued: number;
  running: number;
  mock_runs: number;
  rate: number | null;
  per_engine: EngineHealth[];
  failures: FailedRun[];
  last_collection_at: string | null;
  mock_mode: boolean;
  is_demo?: boolean;
  configured_engines?: EngineType[];
}

export interface RunNowResponse {
  day: string;
  trigger: string;
  scheduled: number;
  already_scheduled: number;
  enqueued: number;
  skipped_cap: number;
  answers: { answer_id: string; prompt_id: string; engine: EngineType; run_index: number }[];
}

export interface AnswerCitation {
  url: string;
  title: string | null;
  position: number | null;
  is_brand_owned: boolean;
  competitor_id: string | null;
}

export interface AnswerMention {
  entity_kind: string;
  competitor_id: string | null;
  recommended: boolean | null;
  sentiment: string | null;
  linked: boolean;
  excerpt: string | null;
  accuracy_status?: string;
  hallucination_flags?: { kind: string; severity: string; detail: string }[];
}

export interface PromptAnswer {
  id: string;
  engine: EngineType;
  run_index: number;
  status: string;
  geo: string | null;
  day: string | null;
  collected_at: string | null;
  latency_ms: number | null;
  model_label: string | null;
  attempts: number;
  error: string | null;
  judge_version: string | null;
  mock: boolean;
  raw_text: string | null;
  search_queries?: string[];
  citations: AnswerCitation[];
  mentions: AnswerMention[];
}

export interface GapEvidence {
  answer_id: string;
  engine: string;
  run_index: number;
  day: string | null;
  collected_at: string | null;
  brand_mentioned: boolean;
  competitor_mentioned: boolean;
  excerpt: string | null;
  citations: { url: string; title: string | null; owned: boolean }[];
}

export interface GapDetail extends Gap {
  evidence: GapEvidence[];
  why: string;
}

export interface DomainCitation {
  domain: string;
  domain_type: string;
  citations: number;
  answers: number;
  is_brand: boolean;
  is_competitor: boolean;
  share: number;
}

export interface DomainCitationsResponse {
  days: number;
  total_citations: number;
  brand_citations: number;
  brand_share: number | null;
  domains: DomainCitation[];
}

export interface MatrixCompetitor {
  competitor_id: string;
  name: string;
  runs_with_mention: number;
}

export interface MatrixRow {
  prompt_id: string;
  prompt_text: string;
  funnel_stage: string | null;
  runs: number;
  brand_runs: number;
  brand_visible: boolean;
  competitors: MatrixCompetitor[];
}

export interface CompetitorMatrixResponse {
  days: number;
  rows: MatrixRow[];
}

export interface CompetitorPage {
  url: string;
  title: string | null;
  citations: number;
}

export interface CompetitorPrompt {
  prompt_id: string;
  prompt_text: string;
  hits: number;
}

export interface CompetitorIntel {
  competitor_id: string;
  name: string;
  domain: string | null;
  mentions: number;
  prompts_present: number;
  citations: number;
  share_of_voice: number | null;
  top_pages: CompetitorPage[];
  gap_prompts: CompetitorPrompt[];
}

export interface CompetitorIntelligenceResponse {
  days: number;
  total_brand_mentions: number;
  total_competitor_mentions: number;
  competitors: CompetitorIntel[];
}

export interface DailyMetric {
  day: string;
  engine: string;
  prompts_tracked: number;
  prompts_visible: number;
  mention_rate: number;
  linked_rate: number;
  brand_citations: number;
  total_citations: number;
  citation_share: number;
  share_of_voice: number;
  avg_sentiment: number;
}

export interface AuditFinding {
  id: string;
  category: string;
  severity: "critical" | "high" | "medium" | "low" | string;
  rule: string;
  detail: string;
  url: string | null;
  fix_owner: string;
  status: string;
  suggested_fix: string | null;
  verified_at: string | null;
  ignore_reason?: string | null;
  verification_result?: "verified_fixed" | "still_present" | "regressed" | null;
  verification_detail?: string | null;
}

export interface AuditRerunResponse {
  audit: AuditDetail;
  rerun_of: string;
  fixed: AuditFinding[];
  still_present: AuditFinding[];
  regressed: AuditFinding[];
  new: AuditFinding[];
}

export interface DevBriefResponse {
  filename: string;
  markdown: string;
}

/** Effective robots.txt decision for one AI crawler (M3). */
export interface RobotsBotRule {
  bot: string;
  group: string;
  allowed: boolean;
  rule: string | null;
}

/** PageSpeed Insights summary persisted in the audit summary (M3). */
export interface AuditSpeed {
  status: "ok" | "not_configured" | "error" | string;
  strategy?: string;
  performance_score?: number | null;
  lcp_ms?: number | null;
  cls?: number | null;
  tbt_ms?: number | null;
  fcp_ms?: number | null;
  si_ms?: number | null;
  final_url?: string;
  fetched_at?: string;
  reason?: string;
}

export interface AuditPage {
  url: string;
  status_code: number | null;
  title: string | null;
  word_count: number | null;
  description: string | null;
  last_crawled_at: string | null;
}

export interface Audit {
  id: string;
  client_id: string;
  started_at: string | null;
  finished_at: string | null;
  score: number | null;
  summary: Record<string, unknown>;
  rerun_of: string | null;
}

export interface AuditDetail extends Audit {
  findings: AuditFinding[];
  pages: AuditPage[];
}

export interface Me {
  user_id: string;
  email: string;
  full_name?: string | null;
  email_verified?: boolean;
  org_id: string | null;
  role: string | null;
  client_ids: string[];
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function tryRefreshSession(): Promise<boolean> {
  if (typeof window === "undefined") return false;
  if (!refreshPromise) {
    refreshPromise = (async () => {
      try {
        const csrf = getCsrfToken();
        const res = await fetch(`${API_BASE}/api/v1/auth/refresh`, {
          method: "POST",
          credentials: "include",
          headers: csrf ? { "X-CSRF-Token": csrf } : undefined,
        });
        return res.ok;
      } catch {
        return false;
      } finally {
        refreshPromise = null;
      }
    })();
  }
  return refreshPromise;
}

const NO_REFRESH_PATHS = new Set([
  "/auth/login",
  "/auth/signup",
  "/auth/refresh",
  "/auth/dev-login",
  "/auth/verify-email",
  "/auth/forgot-password",
  "/auth/reset-password",
  "/auth/invitations/accept",
]);

const MUTATING_METHODS = new Set(["POST", "PUT", "PATCH", "DELETE"]);

async function apiFetch(path: string, init: RequestInit = {}, canRefresh = true): Promise<Response> {
  const headers = new Headers(init.headers);
  if (init.body !== undefined && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const method = (init.method ?? "GET").toUpperCase();
  if (MUTATING_METHODS.has(method)) {
    const csrf = getCsrfToken();
    if (csrf && !headers.has("X-CSRF-Token")) {
      headers.set("X-CSRF-Token", csrf);
    }
  }

  let response = await fetch(`${API_BASE}/api/v1${path}`, {
    cache: "no-store",
    credentials: "include",
    ...init,
    headers,
  });

  if (response.status === 401 && canRefresh && !NO_REFRESH_PATHS.has(path)) {
    const refreshed = await tryRefreshSession();
    if (refreshed) {
      const retryHeaders = new Headers(init.headers);
      if (init.body !== undefined && !retryHeaders.has("Content-Type")) {
        retryHeaders.set("Content-Type", "application/json");
      }
      if (MUTATING_METHODS.has(method)) {
        const nextCsrf = getCsrfToken();
        if (nextCsrf) retryHeaders.set("X-CSRF-Token", nextCsrf);
      }
      response = await fetch(`${API_BASE}/api/v1${path}`, {
        cache: "no-store",
        credentials: "include",
        ...init,
        headers: retryHeaders,
      });
    }
  }

  if (response.status === 401 && typeof window !== "undefined") {
    clearToken();
    const cur = window.location.pathname + window.location.search;
    const publicAuthPaths = ["/login", "/signup", "/verify-email", "/forgot-password", "/reset-password", "/invite"];
    if (!publicAuthPaths.some((p) => window.location.pathname.startsWith(p))) {
      const next = cur && cur.startsWith("/") && !cur.startsWith("//") ? `?next=${encodeURIComponent(cur)}` : "";
      window.location.href = `/login${next}`;
    }
    throw new ApiError(401, "Unauthorized");
  }

  if (!response.ok) {
    let detail = response.statusText;
    try {
      const body = (await response.json()) as { detail?: string };
      if (body.detail) detail = body.detail;
    } catch {
      // non-JSON error body; keep statusText
    }
    throw new ApiError(response.status, detail);
  }

  return response;
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await apiFetch(path, init);
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export const api = {
  get: <T>(path: string) => request<T>(path),
  post: <T>(path: string, body?: unknown) =>
    request<T>(path, { method: "POST", body: body === undefined ? undefined : JSON.stringify(body) }),
  put: <T>(path: string, body?: unknown) =>
    request<T>(path, { method: "PUT", body: body === undefined ? undefined : JSON.stringify(body) }),
  patch: <T>(path: string, body?: unknown) =>
    request<T>(path, { method: "PATCH", body: body === undefined ? undefined : JSON.stringify(body) }),
  delete: <T>(path: string) => request<T>(path, { method: "DELETE" }),
};

export interface AuthConfig {
  dev_login_enabled: boolean;
  require_verified_email: boolean;
}

export interface SignupResult {
  status: string;
  message: string;
  user_id: string;
  email: string;
  email_verified: boolean;
  dev_action_url?: string | null;
}

export interface MessageResult {
  status: string;
  message: string;
  dev_action_url?: string | null;
}

export interface InvitationItem {
  id: string;
  org_id: string;
  email: string;
  role: string;
  client_ids: string[];
  expires_at: string;
  accepted_at?: string | null;
  revoked_at?: string | null;
  created_at: string;
  invite_url?: string | null;
}

export interface InvitationPreview {
  invite_id: string;
  org_name: string;
  email: string;
  role: string;
  clients: { id: string; name: string }[];
  expires_at: string;
}

export const authApi = {
  config: () => request<AuthConfig>("/auth/config"),
  signup: (data: { email: string; password: string; full_name?: string; org_name?: string }) =>
    request<SignupResult>("/auth/signup", { method: "POST", body: JSON.stringify(data) }),
  login: async (email: string, password: string): Promise<Me> => {
    const user = await request<Me>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    });
    clearToken();
    setCachedUser(user);
    return user;
  },
  verifyEmail: (token: string) =>
    request<MessageResult>("/auth/verify-email", { method: "POST", body: JSON.stringify({ token }) }),
  resendVerification: (email: string) =>
    request<MessageResult>("/auth/resend-verification", { method: "POST", body: JSON.stringify({ email }) }),
  forgotPassword: (email: string) =>
    request<MessageResult>("/auth/forgot-password", { method: "POST", body: JSON.stringify({ email }) }),
  resetPassword: (token: string, new_password: string) =>
    request<MessageResult>("/auth/reset-password", {
      method: "POST",
      body: JSON.stringify({ token, new_password }),
    }),
  logout: () => logout("/login"),
  logoutAll: async (): Promise<void> => {
    await request<MessageResult>("/auth/logout-all", { method: "POST" });
    clearToken();
    if (typeof window !== "undefined") {
      window.location.href = "/login";
    }
  },
  listInvitations: () => api.get<InvitationItem[]>("/auth/invitations"),
  createInvitation: (data: { email: string; role: string; client_ids: string[]; expires_days?: number }) =>
    api.post<InvitationItem>("/auth/invitations", data),
  revokeInvitation: (inviteId: string) =>
    api.post<MessageResult>(`/auth/invitations/${inviteId}/revoke`),
  previewInvitation: (token: string) =>
    api.get<InvitationPreview>(`/auth/invitations/preview?token=${encodeURIComponent(token)}`),
  acceptInvitation: async (data: { token: string; password: string; full_name?: string }): Promise<Me> => {
    const user = await request<Me>("/auth/invitations/accept", {
      method: "POST",
      body: JSON.stringify(data),
    });
    clearToken();
    setCachedUser(user);
    return user;
  },
};

/** Dev login: exchange email for an httpOnly session cookie (ENVIRONMENT != production only). */
export async function devLogin(email: string): Promise<string> {
  const res = await fetch(`${API_BASE}/api/v1/auth/dev-login`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, set_cookies: true }),
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = (await res.json()) as { detail?: string };
      if (body.detail) detail = body.detail;
    } catch {
      // ignore
    }
    throw new ApiError(res.status, detail);
  }
  const data = (await res.json()) as { access_token: string };
  clearToken();
  return data.access_token;
}

export const audits = {
  list: (clientId: string) => api.get<Audit[]>(`/clients/${clientId}/audits`),
  get: (clientId: string, auditId: string) =>
    api.get<AuditDetail>(`/clients/${clientId}/audits/${auditId}`),
  start: (clientId: string, url?: string) =>
    api.post<AuditDetail>(`/clients/${clientId}/audits`, url ? { url } : {}),
  previewStart: (clientId: string, url?: string) =>
    api.post<ActionPreviewPayload>(`/clients/${clientId}/audits?dry_run=true`, url ? { url } : {}),
  rerun: (clientId: string, auditId: string) =>
    api.post<AuditRerunResponse>(`/clients/${clientId}/audits/${auditId}/rerun`),
  previewRerun: (clientId: string, auditId: string) =>
    api.post<ActionPreviewPayload>(`/clients/${clientId}/audits/${auditId}/rerun?dry_run=true`),
  updateFinding: (clientId: string, auditId: string, findingId: string, status: string, reason?: string) =>
    api.patch<AuditFinding>(`/clients/${clientId}/audits/${auditId}/findings/${findingId}`, { status, reason }),
  brief: (clientId: string, auditId: string) =>
    api.get<DevBriefResponse>(`/clients/${clientId}/audits/${auditId}/brief`),
};

export interface BotTelemetryResponse {
  client_id: string;
  days: number;
  total_hits: number;
  by_bot: { bot_name: string; hits: number; last_seen: string | null }[];
  top_paths: { path: string; hits: number }[];
}

export const edgeApi = {
  botTelemetry: (clientId: string, days = 30) =>
    api.get<BotTelemetryResponse>(`/clients/${clientId}/edge/bot-telemetry?days=${days}`),
  llmsTxt: (clientId: string) =>
    api.get<{ client_id: string; filename: string; content: string }>(`/clients/${clientId}/edge/llms-txt`),
};

const SELECTED_CLIENT_KEY = "footnote_client_id";

export function getSelectedClientId(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(SELECTED_CLIENT_KEY);
}

/** Emitted on window whenever the active client changes (OpsHeader listens). */
export const CLIENT_CHANGED_EVENT = "footnote:client-changed";

export function setSelectedClientId(id: string): void {
  window.localStorage.setItem(SELECTED_CLIENT_KEY, id);
  window.dispatchEvent(new CustomEvent(CLIENT_CHANGED_EVENT, { detail: id }));
}

export const clients = {
  list: (includeDemo = false) =>
    api.get<ClientSummary[]>(`/clients${includeDemo ? "?include_demo=true" : ""}`),
  create: (input: { name: string; primary_domain: string; industry?: string }) =>
    api.post<Client>("/clients", input),
};

/** Website-scoped API: setup checklist, dashboard, brand memory and entities. */
export const websites = {
  list: (includeDemo = false) =>
    api.get<ClientSummary[]>(`/clients${includeDemo ? "?include_demo=true" : ""}`),
  setup: (id: string) => api.get<SetupResponse>(`/clients/${id}/setup`),
  dashboard: (id: string) => api.get<WebsiteDashboard>(`/clients/${id}/dashboard`),
  activity: (id: string, limit = 40) =>
    api.get<{ client_id: string; items: ClientActivityItem[] }>(`/clients/${id}/activity?limit=${limit}`),
  previewAutoCalibrate: (
    id: string,
    body?: { target_prompts?: number; run_audit?: boolean; run_mock_baseline?: boolean },
  ) => api.post<ActionPreviewPayload>(`/clients/${id}/onboarding/auto-calibrate?dry_run=true`, body ?? {}),
  autoCalibrate: (
    id: string,
    body?: { target_prompts?: number; run_audit?: boolean; run_mock_baseline?: boolean },
  ) =>
    api.post<{
      client_id: string;
      homepage_reachable: boolean;
      homepage_url?: string | null;
      homepage_title?: string | null;
      profile_seeded: boolean;
      memory_chunks_created: number;
      personas_created: number;
      created_personas: string[];
      prompts_created: number;
      created_prompts_sample: string[];
      configured_engines: string[];
      audit_id: string | null;
      audit_score: number | null;
      audit_findings_count?: number | null;
      baseline_runs: number;
      steps: { step: string; status: string; detail: string; href?: string | null }[];
    }>(`/clients/${id}/onboarding/auto-calibrate`, body ?? {}),
  brandProfile: {
    get: (id: string) => api.get<BrandProfile>(`/clients/${id}/brand-profile`),
    put: (id: string, profile: Omit<BrandProfile, "client_id" | "updated_at">) =>
      api.put<BrandProfile>(`/clients/${id}/brand-profile`, profile),
  },
  brandMemory: {
    list: (id: string) => api.get<MemoryChunk[]>(`/clients/${id}/brand-memory`),
    ingest: (id: string, body: { kind: "url" | "text"; url?: string; text?: string; title?: string }) =>
      api.post<{ chunks: number; tokens: number; cost_usd: number; title: string }>(
        `/clients/${id}/brand-memory/ingest`,
        body,
      ),
    remove: (id: string, chunkId: string) =>
      api.delete<void>(`/clients/${id}/brand-memory/${chunkId}`),
  },
  competitors: {
    list: (id: string) => api.get<Competitor[]>(`/clients/${id}/competitors`),
    create: (id: string, body: { name: string; domain?: string; aliases?: string[] }) =>
      api.post<Competitor>(`/clients/${id}/competitors`, body),
    remove: (id: string, competitorId: string) =>
      api.delete<void>(`/clients/${id}/competitors/${competitorId}`),
  },
  personas: {
    list: (id: string) => api.get<Persona[]>(`/clients/${id}/personas`),
    create: (id: string, body: { name: string; description?: string }) =>
      api.post<Persona>(`/clients/${id}/personas`, body),
    remove: (id: string, personaId: string) => api.delete<void>(`/clients/${id}/personas/${personaId}`),
  },
};

export const promptsApi = {
  list: (clientId: string) => api.get<PromptListItem[]>(`/clients/${clientId}/prompts`),
  create: (clientId: string, body: { text: string; engines?: EngineType[] }) =>
    api.post<Prompt>(`/clients/${clientId}/prompts`, body),
  update: (clientId: string, promptId: string, body: Partial<Pick<Prompt, "text" | "is_active">>) =>
    api.patch<Prompt>(`/clients/${clientId}/prompts/${promptId}`, body),
  importCsv: (clientId: string, csvText: string, engines?: EngineType[]) =>
    api.post<{
      created: number;
      skipped_duplicates: number;
      skipped_cap: number;
      engines?: string[];
      imported_sample?: string[];
    }>(
      `/clients/${clientId}/prompts/import-csv`,
      { csv_text: csvText, ...(engines ? { engines } : {}) },
    ),
  previewImportCsv: (clientId: string, csvText: string, engines?: EngineType[]) =>
    api.post<ActionPreviewPayload>(
      `/clients/${clientId}/prompts/import-csv?dry_run=true`,
      { csv_text: csvText, ...(engines ? { engines } : {}) },
    ),
  exportCsv: async (clientId: string): Promise<string> => {
    const res = await apiFetch(`/clients/${clientId}/prompts/export-csv`);
    return await res.text();
  },
};

export interface EngineProbeItem {
  engine: string;
  status: string;
  available: boolean;
  model_label?: string | null;
  error?: string | null;
  latency_ms?: number | null;
  probed_at: string;
}

export interface EngineCheckResponse {
  checked_at: string;
  results: EngineProbeItem[];
  available_engines: string[];
  unavailable_engines: string[];
  estimated_cost_usd: number;
}

export const collectionApi = {
  health: (clientId: string, days = 7) =>
    api.get<CollectionHealth>(`/clients/${clientId}/collection/health?days=${days}`),
  previewEngineCheck: (clientId: string) =>
    api.post<ActionPreviewPayload>(`/clients/${clientId}/collection/engine-check?dry_run=true`, {}),
  runEngineCheck: (clientId: string) =>
    api.post<EngineCheckResponse>(`/clients/${clientId}/collection/engine-check`, {}),
  previewRunNow: (clientId: string, promptId?: string, mock = false) =>
    api.post<ActionPreviewPayload>(
      `/clients/${clientId}/collection/run?dry_run=true`,
      promptId ? { prompt_id: promptId, mock } : { mock },
    ),
  runNow: (clientId: string, promptId?: string, mock = false) =>
    api.post<RunNowResponse>(
      `/clients/${clientId}/collection/run`,
      promptId ? { prompt_id: promptId, mock } : { mock },
    ),
  answers: (clientId: string, promptId: string, days = 14) =>
    api.get<PromptAnswer[]>(`/clients/${clientId}/prompts/${promptId}/answers?days=${days}`),
  series: (clientId: string, promptId: string, days = 14) =>
    api.get<PromptSeriesPoint[]>(`/clients/${clientId}/prompts/${promptId}/series?days=${days}`),
};

export const researchApi = {
  previewGenerate: (clientId: string, limit = 20) =>
    api.post<ActionPreviewPayload>(`/clients/${clientId}/research/generate?dry_run=true`, { limit }),
  generate: (clientId: string, limit = 20) =>
    api.post<GenerateResponse>(`/clients/${clientId}/research/generate`, { limit }),
  candidates: (clientId: string, status: string = "pending") =>
    api.get<PromptCandidate[]>(`/clients/${clientId}/research/candidates?status=${status}`),
  accept: (clientId: string, candidateId: string, body: { text?: string }) =>
    api.post<{ candidate: PromptCandidate; prompt_id: string | null }>(
      `/clients/${clientId}/research/candidates/${candidateId}/accept`,
      body,
    ),
  reject: (clientId: string, candidateId: string) =>
    api.post<{ candidate: PromptCandidate; prompt_id: string | null }>(
      `/clients/${clientId}/research/candidates/${candidateId}/reject`,
    ),
};

export const gapsApi = {
  list: (clientId: string) => api.get<Gap[]>(`/clients/${clientId}/gaps`),
  detail: (clientId: string, gapId: string) =>
    api.get<GapDetail>(`/clients/${clientId}/gaps/${gapId}`),
  setStatus: (clientId: string, gapId: string, status: string, opts?: { reason?: string; manual_override?: boolean }) =>
    api.patch<Gap>(`/clients/${clientId}/gaps/${gapId}`, { status, ...opts }),
};

export interface ProofRunSummary {
  answer_id: string;
  engine: string;
  run_index: number;
  collected_at: string | null;
  brand_mentioned: boolean;
  brand_cited: boolean;
}

export interface UnifiedIssue {
  issue_key: string;
  source_type: "audit_finding" | "gap" | "failed_run" | "stale_content" | "integration";
  source_id: string;
  audit_id: string | null;
  prompt_id: string | null;
  content_item_id: string | null;
  impact_score: number;
  severity: "critical" | "high" | "medium" | "low" | string;
  category: string;
  rule_or_type: string;
  status: string;
  what_wrong: string;
  why_matters: string;
  evidence: string[];
  url: string | null;
  owner: "platform" | "agency_ops" | "client_dev" | "client_external" | string;
  owner_label: string;
  remediation_mode: "do" | "draft" | "cannot_fix";
  action_label: string | null;
  cannot_fix_reason: string | null;
  verify_supported: boolean;
  verification_result: "verified_fixed" | "still_present" | "regressed" | null;
  verification_detail: string | null;
  verified_at: string | null;
  ignore_reason: string | null;
  manual_override: boolean;
  manual_override_reason: string | null;
  proof_runs: ProofRunSummary[];
  target_href: string | null;
}

export interface UnifiedIssuesResponse {
  client_id: string;
  total: number;
  unresolved: number;
  issues: UnifiedIssue[];
}

export interface DevFixSnippetResponse {
  issue_key: string;
  rule: string;
  target_url: string;
  snippet_language: string;
  snippet_code: string;
  instructions: string;
  filename: string;
  dev_brief_md: string;
}

export interface VerifyIssueResponse {
  issue_key: string;
  before_status: string;
  after_status: string;
  verification_result: "verified_fixed" | "still_present" | "regressed";
  verification_detail: string;
  proof_runs: ProofRunSummary[];
}

export interface ApplyFixResponse {
  issue_key: string;
  before: Record<string, unknown>;
  after: Record<string, unknown>;
  detail: string;
  target_href: string | null;
}

export const fixApi = {
  issues: (clientId: string) =>
    api.get<UnifiedIssuesResponse>(`/clients/${clientId}/fix/issues`),
  previewApply: (clientId: string, issueKey: string) =>
    api.post<ActionPreviewPayload>(`/clients/${clientId}/fix/issues/${encodeURIComponent(issueKey)}/apply?dry_run=true`, {}),
  apply: (clientId: string, issueKey: string) =>
    api.post<ApplyFixResponse>(`/clients/${clientId}/fix/issues/${encodeURIComponent(issueKey)}/apply`, {}),
  previewDraft: (clientId: string, issueKey: string) =>
    api.post<ActionPreviewPayload>(`/clients/${clientId}/fix/issues/${encodeURIComponent(issueKey)}/draft?dry_run=true`, {}),
  draft: (clientId: string, issueKey: string) =>
    api.post<DevFixSnippetResponse>(`/clients/${clientId}/fix/issues/${encodeURIComponent(issueKey)}/draft`, {}),
  previewVerify: (clientId: string, issueKey: string) =>
    api.post<ActionPreviewPayload>(`/clients/${clientId}/fix/issues/${encodeURIComponent(issueKey)}/verify?dry_run=true`, {}),
  verify: (clientId: string, issueKey: string) =>
    api.post<VerifyIssueResponse>(`/clients/${clientId}/fix/issues/${encodeURIComponent(issueKey)}/verify`, {}),
  mark: (
    clientId: string,
    issueKey: string,
    body: { status: string; reason?: string; manual_override?: boolean },
  ) => api.post<{ issue_key: string; before_status: string; after_status: string; reason?: string | null; manual_override?: boolean }>(
    `/clients/${clientId}/fix/issues/${encodeURIComponent(issueKey)}/mark`,
    body,
  ),
};

export const trackingApi = {
  domains: (clientId: string, days = 7) =>
    api.get<DomainCitationsResponse>(`/clients/${clientId}/citations/domains?days=${days}`),
  matrix: (clientId: string, days = 7) =>
    api.get<CompetitorMatrixResponse>(`/clients/${clientId}/competitors/matrix?days=${days}`),
  competitorIntelligence: (clientId: string, days = 7) =>
    api.get<CompetitorIntelligenceResponse>(
      `/clients/${clientId}/competitors/intelligence?days=${days}`,
    ),
  dailyMetrics: (clientId: string, days = 14) =>
    api.get<DailyMetric[]>(`/clients/${clientId}/metrics/daily?days=${days}`),
};

export interface BriefOutlineSection {
  heading: string;
  points: string[];
  sources_needed?: string[];
}

export interface ContentClaim {
  text?: string;
  claim?: string;
  source?: string;
  status?: string;
  verified?: boolean;
  waived?: boolean;
  verified_by?: string;
  verified_by_id?: string;
  verified_at?: string;
  verification_note?: string;
  source_used?: string;
}

export interface ContentBrief {
  id: string;
  client_id: string;
  title: string | null;
  angle: string | null;
  outline: BriefOutlineSection[];
  sources: string[];
  status: string;
  gap_ids: string[];
  grounding_rules: Record<string, unknown>;
  agent_run_id: string | null;
  created_at: string | null;
  item_count?: number;
  approval_id?: string | null;
  approval_status?: string;
  approval_comment?: string | null;
  prompts?: Array<{ id: string; text: string; funnel_stage?: string; kind?: string }>;
}

export interface ContentVersionSummary {
  id: string;
  version_no: number;
  title: string;
  author_kind: string;
  word_count: number;
  reading_time_min: number | null;
  created_at: string;
  approval_status?: string;
}

export interface ContentVersion extends ContentVersionSummary {
  content_item_id: string;
  body_md: string;
  body_html: string | null;
  jsonld: Record<string, unknown>;
  meta: Record<string, unknown>;
  claims: ContentClaim[];
  approval_id?: string | null;
  approval_comment?: string | null;
}

export interface ContentItem {
  id: string;
  client_id: string;
  brief_id: string | null;
  brief?: { id: string; title: string; angle: string; outline: BriefOutlineSection[]; sources: string[] } | null;
  type: string;
  slug: string | null;
  status: "idea" | "briefed" | "drafting" | "in_review" | "client_review" | "approved" | "scheduled" | "published" | "refresh_needed" | "archived";
  title: string;
  current_version_id: string | null;
  current_version?: ContentVersion | null;
  version_no?: number;
  word_count?: number;
  reading_time_min?: number | null;
  claims_count?: number;
  approval_id?: string | null;
  approval_status?: string;
  publish_target_kind?: string | null;
  publish_target_id?: string | null;
  published_url?: string | null;
  published_at?: string | null;
  decay_score?: number;
  created_at: string | null;
  versions?: ContentVersionSummary[];
  prompts?: Array<{ id: string; text: string; funnel_stage?: string; is_primary?: boolean }>;
  publications?: Array<{ id: string; status: string; url?: string; external_id?: string; published_at?: string; error?: string }>;
}

export interface ApprovalItem {
  id: string;
  subject_type: "brief" | "version" | "outreach" | "refresh" | "memo";
  subject_id: string;
  title: string;
  subtitle: string | null;
  item_id: string | null;
  item_status: string | null;
  status: "pending" | "approved" | "rejected" | "changes_requested";
  comment: string | null;
  requested_by: string | null;
  reviewer_id: string | null;
  requested_at: string | null;
  decided_at: string | null;
}

export interface KanbanCard {
  id: string;
  type: "Gap" | "Brief" | "Draft";
  title: string;
  subtitle?: string;
  gap_id?: string;
  brief_id?: string;
  item_id?: string;
  current_version_id?: string;
  status: string;
  approval_id?: string | null;
  approval_status?: string | null;
  published_url?: string | null;
  decay_score?: number;
}

export interface PipelineKanbanColumn {
  id: string;
  name: string;
  count: number;
  items: KanbanCard[];
}

export interface PipelineKanbanResponse {
  columns: PipelineKanbanColumn[];
}

export interface VersionDiffResponse {
  v1: number;
  v2: number;
  diff: string[];
  word_count_change: number;
}

export const contentApi = {
  pipeline: (clientId: string) =>
    api.get<PipelineKanbanResponse>(`/clients/${clientId}/content/pipeline`),
  listItems: (clientId: string, params?: { status?: string; type?: string; limit?: number; offset?: number }) => {
    const q = new URLSearchParams();
    if (params?.status) q.set("status", params.status);
    if (params?.type) q.set("type", params.type);
    if (params?.limit) q.set("limit", String(params.limit));
    if (params?.offset) q.set("offset", String(params.offset));
    const qs = q.toString() ? `?${q.toString()}` : "";
    return api.get<ContentItem[]>(`/clients/${clientId}/content/items${qs}`);
  },
  getItem: (clientId: string, itemId: string) =>
    api.get<ContentItem>(`/clients/${clientId}/content/items/${itemId}`),
  createItem: (clientId: string, body: { brief_id?: string; type?: string; title?: string; slug?: string }) =>
    api.post<{ id: string; status: string; created_at: string }>(`/clients/${clientId}/content/items`, body),
  updateItem: (clientId: string, itemId: string, body: { status?: string; slug?: string; type?: string; publish_target_id?: string }) =>
    api.patch<{ id: string; status: string }>(`/clients/${clientId}/content/items/${itemId}`, body),
  previewUpdateItem: (clientId: string, itemId: string, body: { status?: string; slug?: string; type?: string; publish_target_id?: string }) =>
    api.patch<ActionPreviewPayload>(`/clients/${clientId}/content/items/${itemId}?dry_run=true`, body),
  listBriefs: (clientId: string, status?: string) =>
    api.get<ContentBrief[]>(`/clients/${clientId}/content/briefs${status ? `?status=${status}` : ""}`),
  getBrief: (clientId: string, briefId: string) =>
    api.get<ContentBrief>(`/clients/${clientId}/content/briefs/${briefId}`),
  createBrief: (clientId: string, body: Partial<ContentBrief>) =>
    api.post<{ id: string; status: string; created_at: string }>(`/clients/${clientId}/content/briefs`, body),
  generateBrief: (clientId: string, gapId: string) =>
    api.post<{ brief_id: string; title: string; outline: BriefOutlineSection[] }>(`/clients/${clientId}/content/briefs/generate`, { gap_id: gapId }),
  previewGenerateBrief: (clientId: string, gapId: string) =>
    api.post<ActionPreviewPayload>(`/clients/${clientId}/content/briefs/generate?dry_run=true`, { gap_id: gapId }),
  generateDraft: (clientId: string, briefId: string, itemId?: string) =>
    api.post<{ content_item_id: string; version_id: string; version_no: number; title: string; body_md: string; claims: ContentClaim[] }>(
      `/clients/${clientId}/content/drafts/generate`,
      { brief_id: briefId, content_item_id: itemId }
    ),
  previewGenerateDraft: (clientId: string, briefId: string, itemId?: string) =>
    api.post<ActionPreviewPayload>(
      `/clients/${clientId}/content/drafts/generate?dry_run=true`,
      { brief_id: briefId, content_item_id: itemId }
    ),
  listVersions: (clientId: string, itemId: string) =>
    api.get<ContentVersionSummary[]>(`/clients/${clientId}/content/items/${itemId}/versions`),
  getVersion: (clientId: string, itemId: string, versionId: string) =>
    api.get<ContentVersion>(`/clients/${clientId}/content/items/${itemId}/versions/${versionId}`),
  createVersion: (clientId: string, itemId: string, body: { title: string; body_md: string; body_html?: string; claims?: ContentClaim[]; meta?: Record<string, unknown> }) =>
    api.post<{ id: string; version_no: number; word_count: number; reading_time_min: number; status: string }>(
      `/clients/${clientId}/content/items/${itemId}/versions`,
      body
    ),
  previewCreateVersion: (clientId: string, itemId: string, body: { title: string; body_md: string; body_html?: string; claims?: ContentClaim[]; meta?: Record<string, unknown> }) =>
    api.post<ActionPreviewPayload>(
      `/clients/${clientId}/content/items/${itemId}/versions?dry_run=true`,
      body
    ),
  verifyClaim: (
    clientId: string,
    itemId: string,
    versionId: string,
    claimIndex: number,
    body: { decision: "verify" | "waive"; note: string; source_used?: string }
  ) =>
    api.post<{
      status: string;
      item_id: string;
      version_id: string;
      claim_index: number;
      previous_status: string;
      new_status: "verified" | "waived";
      verified_by: string;
      verified_at: string;
      verification_note: string;
      source_used?: string;
      unverified_remaining: number;
      claim: ContentClaim;
      claims: ContentClaim[];
    }>(
      `/clients/${clientId}/content/items/${itemId}/versions/${versionId}/claims/${claimIndex}/verify`,
      body
    ),
  diffVersions: (clientId: string, itemId: string, v1: number, v2: number) =>
    api.get<VersionDiffResponse>(`/clients/${clientId}/content/items/${itemId}/diff?v1=${v1}&v2=${v2}`),
  listApprovals: (clientId: string, status?: string) =>
    api.get<ApprovalItem[]>(`/clients/${clientId}/content/approvals${status ? `?status=${status}` : ""}`),
  actionApproval: (clientId: string, approvalId: string, action: "approve" | "reject" | "request_changes", comment?: string) =>
    api.post<{ status: string; new_status: string }>(`/clients/${clientId}/content/approvals/${approvalId}/action`, { action, comment }),
  previewActionApproval: (clientId: string, approvalId: string, action: "approve" | "reject" | "request_changes", comment?: string) =>
    api.post<ActionPreviewPayload>(`/clients/${clientId}/content/approvals/${approvalId}/action?dry_run=true`, { action, comment }),
};

export interface PublishTarget {
  id: string;
  client_id: string;
  name?: string;
  kind: "wordpress" | "feeds" | "webhook" | "webflow" | "shopify" | "ghost" | string;
  is_default: boolean;
  status: string;
  config: Record<string, unknown>;
  last_tested_at?: string;
  last_test_status?: string;
  last_test_error?: string;
  created_at?: string;
  updated_at?: string;
}

export interface PublishTargetCreate {
  name: string;
  kind: string;
  is_default?: boolean;
  config: Record<string, unknown>;
}

export interface PublishTargetTestResponse {
  status: "success" | "failed";
  detail: string;
  latency_ms: number;
  data?: Record<string, unknown>;
}

export interface PublicationRecord {
  id: string;
  content_item_id: string;
  client_id: string;
  version_id?: string;
  target_id?: string;
  external_id?: string;
  url?: string;
  status: "queued" | "running" | "succeeded" | "failed" | string;
  error?: string;
  title?: string;
  jsonld_verified: boolean;
  canonical_verified: boolean;
  http_status?: number;
  verified_at?: string;
  published_at?: string;
}

export const publishingApi = {
  listTargets: (clientId: string) =>
    api.get<PublishTarget[]>(`/clients/${clientId}/publish-targets`),
  createTarget: (clientId: string, body: PublishTargetCreate) =>
    api.post<PublishTarget>(`/clients/${clientId}/publish-targets`, body),
  getTarget: (clientId: string, targetId: string) =>
    api.get<PublishTarget>(`/clients/${clientId}/publish-targets/${targetId}`),
  updateTarget: (clientId: string, targetId: string, body: Partial<PublishTargetCreate> & { status?: string }) =>
    api.patch<PublishTarget>(`/clients/${clientId}/publish-targets/${targetId}`, body),
  deleteTarget: (clientId: string, targetId: string) =>
    api.delete<{ status: string }>(`/clients/${clientId}/publish-targets/${targetId}`),
  testTarget: (clientId: string, targetId: string) =>
    api.post<PublishTargetTestResponse>(`/clients/${clientId}/publish-targets/${targetId}/test`),
  previewPublishItem: (clientId: string, itemId: string, body?: { target_id?: string; post_status?: string }) =>
    api.post<ActionPreviewPayload>(
      `/clients/${clientId}/content-items/${itemId}/publish?dry_run=true`,
      body || {}
    ),
  publishItem: (clientId: string, itemId: string, body?: { target_id?: string; post_status?: string }) =>
    api.post<{ status: string; publication_id: string; target_id: string; message: string }>(
      `/clients/${clientId}/content-items/${itemId}/publish`,
      body || {}
    ),
  listPublications: (clientId: string, itemId?: string) =>
    api.get<PublicationRecord[]>(`/clients/${clientId}/publications${itemId ? `?content_item_id=${itemId}` : ""}`),
};

// ───────────── M6 Growth & Retention APIs ─────────────

export interface KPIOverview {
  published_content: number;
  won_gaps: number;
  ai_mentions: number;
  brand_citations?: number;
  citation_share_pct: number;
  estimated_referral_value: number;
  days: number;
}

export interface TimeseriesPoint {
  day: string;
  brand_mentions: number;
  competitor_mentions: number;
  citation_share: number;
}

export interface WonGapProofCitation {
  engine?: string;
  rank?: number;
  url?: string;
  collected_at?: string;
}

export interface WonGap {
  id: string;
  prompt_text: string | null;
  gap_type: string;
  closed_at: string | null;
  proof_citations: WonGapProofCitation[];
  published_url: string | null;
}

export interface EngineShare {
  engine: string;
  mention_rate: number;
  citation_share: number;
  prompts_visible: number;
  prompts_tracked: number;
}

export const analyticsApi = {
  getOverview: (clientId: string, days: number = 30) =>
    api.get<KPIOverview>(`/clients/${clientId}/analytics/overview?days=${days}`),
  getTimeseries: (clientId: string, days: number = 30) =>
    api.get<TimeseriesPoint[]>(`/clients/${clientId}/analytics/timeseries?days=${days}`),
  getWonGaps: (clientId: string, days: number = 30) =>
    api.get<WonGap[]>(`/clients/${clientId}/analytics/won-gaps?days=${days}`),
  getEngineShare: (clientId: string, days: number = 30) =>
    api.get<EngineShare[]>(`/clients/${clientId}/analytics/engine-share?days=${days}`),
};

export interface RefreshProposal {
  id: string;
  client_id: string;
  content_item_id: string;
  status: "pending" | "approved" | "rejected" | string;
  reason_json?: Record<string, unknown>;
  diff_summary?: string;
  proposed_version_id?: string;
  reviewer_id?: string;
  decided_at?: string;
  created_at?: string;
  item_title?: string;
  slug?: string;
  decay_score?: number;
}

export const refreshApi = {
  previewScan: (clientId: string) =>
    api.post<ActionPreviewPayload>(`/clients/${clientId}/refresh/scan?dry_run=true`),
  scan: (clientId: string) =>
    api.post<{ scanned: number; decayed_found: number; proposals_created: number; decay_threshold: number }>(
      `/clients/${clientId}/refresh/scan`
    ),
  listProposals: (clientId: string, status?: string) =>
    api.get<RefreshProposal[]>(`/clients/${clientId}/refresh/proposals${status ? `?status=${status}` : ""}`),
  getProposal: (clientId: string, proposalId: string) =>
    api.get<RefreshProposal>(`/clients/${clientId}/refresh/proposals/${proposalId}`),
  decideProposal: (clientId: string, proposalId: string, decision: "approved" | "rejected", notes?: string) =>
    api.post<{ status: string; proposal_id: string; decision: string }>(
      `/clients/${clientId}/refresh/proposals/${proposalId}/decide`,
      { decision, notes }
    ),
  proposeItem: (clientId: string, itemId: string, reason?: string) =>
    api.post<RefreshProposal>(`/clients/${clientId}/refresh/items/${itemId}/propose`, { reason }),
};

export interface ThirdPartyTask {
  id: string;
  client_id: string;
  platform: "reddit" | "quora" | "hackernews" | "forum" | "other" | string;
  target_url?: string | null;
  thread_title?: string | null;
  brief?: string | null;
  draft?: string | null;
  assignee?: string | null;
  status: "todo" | "drafting" | "review" | "posted" | "archived" | string;
  posted_url?: string | null;
  due_at?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
}

export const thirdPartyApi = {
  listTasks: (clientId: string, params?: { status?: string; platform?: string }) => {
    const q = new URLSearchParams();
    if (params?.status) q.set("status", params.status);
    if (params?.platform) q.set("platform", params.platform);
    const qs = q.toString();
    return api.get<ThirdPartyTask[]>(`/clients/${clientId}/third-party/tasks${qs ? `?${qs}` : ""}`);
  },
  createTask: (
    clientId: string,
    body: { platform: string; target_url?: string; thread_title?: string; brief?: string }
  ) => api.post<ThirdPartyTask>(`/clients/${clientId}/third-party/tasks`, body),
  getTask: (clientId: string, taskId: string) =>
    api.get<ThirdPartyTask>(`/clients/${clientId}/third-party/tasks/${taskId}`),
  updateTask: (clientId: string, taskId: string, body: Partial<ThirdPartyTask>) =>
    api.patch<ThirdPartyTask>(`/clients/${clientId}/third-party/tasks/${taskId}`, body),
  deleteTask: (clientId: string, taskId: string) =>
    api.delete<{ status: string }>(`/clients/${clientId}/third-party/tasks/${taskId}`),
  previewDraftResponse: (clientId: string, taskId: string) =>
    api.post<ActionPreviewPayload>(`/clients/${clientId}/third-party/tasks/${taskId}/draft?dry_run=true`, {}),
  draftResponse: (clientId: string, taskId: string, context?: string) =>
    api.post<{ task_id: string; status: string; draft: string }>(
      `/clients/${clientId}/third-party/tasks/${taskId}/draft`,
      context ? { context } : {}
    ),
};

export interface OutreachTarget {
  id: string;
  client_id: string;
  domain_id?: string | null;
  domain_name?: string | null;
  contact_name?: string | null;
  contact_email?: string | null;
  rationale?: string | null;
  status: "identified" | "contacted" | "replied" | "won" | "declined" | string;
  citation_frequency?: number;
  created_at?: string | null;
}

export interface OutreachMessage {
  id: string;
  target_id: string;
  client_id: string;
  subject?: string | null;
  body?: string | null;
  approval_id?: string | null;
  approval_status?: string | null;
  sent_at?: string | null;
  reply_status?: string | null;
  created_at?: string | null;
}

export const outreachApi = {
  previewDiscoverTargets: (clientId: string, days: number = 30, minCitations: number = 3) =>
    api.post<ActionPreviewPayload>(
      `/clients/${clientId}/outreach/discover?days=${days}&min_citations=${minCitations}&dry_run=true`
    ),
  discoverTargets: (clientId: string, days: number = 30, minCitations: number = 3) =>
    api.post<{ targets_found: number; targets_created: number; top_domains: Array<Record<string, unknown>> }>(
      `/clients/${clientId}/outreach/discover?days=${days}&min_citations=${minCitations}`
    ),
  listTargets: (clientId: string, status?: string) =>
    api.get<OutreachTarget[]>(`/clients/${clientId}/outreach/targets${status ? `?status=${status}` : ""}`),
  createTarget: (
    clientId: string,
    body: { domain_name?: string; contact_name?: string; contact_email?: string; rationale?: string }
  ) => api.post<OutreachTarget>(`/clients/${clientId}/outreach/targets`, body),
  getTarget: (clientId: string, targetId: string) =>
    api.get<OutreachTarget & { messages: OutreachMessage[] }>(`/clients/${clientId}/outreach/targets/${targetId}`),
  previewDraftPitch: (clientId: string, targetId: string, pitchType?: string) =>
    api.post<ActionPreviewPayload>(`/clients/${clientId}/outreach/targets/${targetId}/draft-pitch?dry_run=true`, {
      pitch_type: pitchType ?? "resource_addition",
    }),
  draftPitch: (clientId: string, targetId: string, pitchType?: string) =>
    api.post<OutreachMessage>(`/clients/${clientId}/outreach/targets/${targetId}/draft-pitch`, {
      pitch_type: pitchType ?? "resource_addition",
    }),
  previewDispatchMessage: (clientId: string, messageId: string) =>
    api.post<ActionPreviewPayload>(`/clients/${clientId}/outreach/messages/${messageId}/dispatch?dry_run=true`),
  dispatchMessage: (clientId: string, messageId: string) =>
    api.post<{ status: string; message_id: string; sent_at?: string; detail: string }>(
      `/clients/${clientId}/outreach/messages/${messageId}/dispatch`
    ),
};

export interface MemoRecord {
  id: string;
  client_id: string;
  period_start?: string | null;
  period_end?: string | null;
  title?: string | null;
  status: "draft" | "review" | "approved" | "published" | "rejected" | string;
  metrics?: Record<string, unknown> | null;
  draft_md?: string | null;
  final_md?: string | null;
  published_at?: string | null;
  created_at?: string | null;
  reviewer_id?: string | null;
}

export const memosApi = {
  listMemos: (clientId: string, status?: string) =>
    api.get<MemoRecord[]>(`/clients/${clientId}/memos${status ? `?status=${status}` : ""}`),
  previewGenerateMemo: (clientId: string, periodDays: number = 30) =>
    api.post<ActionPreviewPayload>(`/clients/${clientId}/memos/generate?dry_run=true`, { period_days: periodDays }),
  generateMemo: (clientId: string, periodDays: number = 30) =>
    api.post<{ id: string; memo_id: string; title: string; status: string }>(
      `/clients/${clientId}/memos/generate`,
      { period_days: periodDays }
    ),
  getMemo: (clientId: string, memoId: string) =>
    api.get<MemoRecord>(`/clients/${clientId}/memos/${memoId}`),
  decideMemo: (
    clientId: string,
    memoId: string,
    action: "approve" | "reject" | "revise",
    comment?: string,
    revisedMd?: string
  ) =>
    api.post<{ status: string; memo_id: string }>(
      `/clients/${clientId}/memos/${memoId}/decide`,
      { action, comment, revised_md: revisedMd }
    ),
  publishMemo: (clientId: string, memoId: string) =>
    api.post<{ status: string; memo_id: string }>(
      `/clients/${clientId}/memos/${memoId}/publish`
    ),
  exportMemo: async (clientId: string, memoId: string): Promise<{ markdown: string }> => {
    const res = await apiFetch(`/clients/${clientId}/memos/${memoId}/export`);
    return { markdown: await res.text() };
  },
};

export const me = async (): Promise<Me> => {
  const user = await api.get<Me>("/auth/me");
  setCachedUser(user);
  return user;
};

/** Resolve the client every ops page should operate on.
 * Prefers the user's explicit selection, else the most recently created client. */
export async function getDefaultClientId(): Promise<string> {
  // Include demo websites: the header select allows them (badged), so the
  // resolver must keep a demo selection instead of silently resetting it.
  const list = await clients.list(true);
  if (list.length === 0) throw new ApiError(404, "No clients — add a website first");
  const selected = getSelectedClientId();
  if (selected && list.some((c) => c.id === selected)) return selected;
  setSelectedClientId(list[0].id);
  return list[0].id;
}

// ─────────────────────────────────────────────────────────────────────────────
// Milestone 7: Client Portal & Admin Typed APIs
// ─────────────────────────────────────────────────────────────────────────────

export interface PortalMe {
  user_id: string;
  email: string;
  role: string;
  active_client_id: string | null;
  active_client_name: string | null;
  is_preview: boolean;
  clients: {
    id: string;
    name: string;
    primary_domain: string;
    industry: string | null;
    status: string;
  }[];
}

export interface PortalRecentMention {
  engine: string;
  query_text: string;
  snippet: string;
  collected_at: string | null;
}

export interface PortalDashboard {
  client_id: string;
  client_name: string;
  primary_domain: string;
  visibility_pct: number;
  citation_share_pct: number;
  content_shipped: number;
  pending_actions: number;
  recent_mentions: PortalRecentMention[];
}

export interface PortalApprovalItem {
  id: string;
  subject_type: string;
  subject_id: string;
  status: string;
  title: string;
  subtitle: string | null;
  requested_at: string;
  comment: string | null;
  preview: {
    excerpt?: string | null;
    word_count?: number | null;
    angle?: string | null;
    url?: string | null;
    diff_summary?: string | null;
  };
}

export interface PortalContentItem {
  id: string;
  slug: string | null;
  type: string;
  status: string;
  title: string;
  word_count: number;
  published_url: string | null;
  published_at: string | null;
  created_at: string;
}

export interface PortalSettings {
  client_id: string;
  name: string;
  primary_domain: string;
  industry: string | null;
  status: string;
  voice: string | null;
  positioning: string | null;
  products_count: number;
  proof_points_count: number;
  banned_claims_count: number;
  publish_targets: { kind: string; status: string }[];
  competitor_domains: string[];
}

export const portalApi = {
  getMe: (clientId?: string) =>
    api.get<PortalMe>(`/portal/me${clientId ? `?client_id=${clientId}` : ""}`),
  getDashboard: (clientId?: string) =>
    api.get<PortalDashboard>(`/portal/dashboard${clientId ? `?client_id=${clientId}` : ""}`),
  listApprovals: (clientId?: string, status?: string) => {
    const params = new URLSearchParams();
    if (clientId) params.set("client_id", clientId);
    if (status) params.set("status", status);
    const qs = params.toString();
    return api.get<PortalApprovalItem[]>(`/portal/approvals${qs ? `?${qs}` : ""}`);
  },
  decideApproval: (
    approvalId: string,
    decision: "approved" | "rejected" | "changes_requested",
    comment?: string
  ) =>
    api.post<PortalApprovalItem>(`/portal/approvals/${approvalId}/decide`, {
      decision,
      comment,
    }),
  listContent: (clientId?: string, status?: string) => {
    const params = new URLSearchParams();
    if (clientId) params.set("client_id", clientId);
    if (status) params.set("status", status);
    const qs = params.toString();
    return api.get<PortalContentItem[]>(`/portal/content${qs ? `?${qs}` : ""}`);
  },
  getSettings: (clientId?: string) =>
    api.get<PortalSettings>(`/portal/settings${clientId ? `?client_id=${clientId}` : ""}`),
};

export interface AdminUser {
  user_id: string;
  email: string;
  role: string;
  org_id: string | null;
  client_ids: string[];
  clients: { id: string; name: string }[];
  created_at: string | null;
}

export interface AuditLogItem {
  id: number;
  org_id: string | null;
  actor: string | null;
  actor_email: string | null;
  action: string;
  entity: string;
  entity_id: string | null;
  meta: Record<string, unknown>;
  at: string;
}

export interface AuditLogResponse {
  items: AuditLogItem[];
  total: number;
}

export interface AgentRunItem {
  id: string;
  client_id: string | null;
  client_name: string | null;
  agent: string;
  model: string | null;
  tokens_in: number | null;
  tokens_out: number | null;
  cost_usd: number | null;
  status: string;
  started_at: string | null;
  finished_at: string | null;
  trace_url: string | null;
}

export interface AdminSpendResponse {
  total_spend_usd: number;
  spend_30d_usd: number;
  total_tokens_in: number;
  total_tokens_out: number;
  total_runs: number;
  by_agent: { agent: string; runs: number; spend_usd: number; tokens: number }[];
  by_model: { model: string; runs: number; spend_usd: number }[];
  by_client: { client_id: string; client_name: string; runs: number; spend_usd: number }[];
}

export interface EngineStatusItem {
  engine: string;
  configured: boolean;
  model: string;
  key_preview: string;
}

export const adminApi = {
  listUsers: () => api.get<AdminUser[]>("/admin/users"),
  createUser: (data: { email: string; role: string; client_ids?: string[]; org_id?: string }) =>
    api.post<AdminUser>("/admin/users", data),
  updateUser: (userId: string, data: { role?: string; client_ids?: string[] }) =>
    api.patch<AdminUser>(`/admin/users/${userId}`, data),
  deleteUser: (userId: string) => api.delete<{ status: string; user_id: string }>(`/admin/users/${userId}`),
  listAuditLogs: (params?: { actor?: string; action?: string; entity?: string; limit?: number; offset?: number }) => {
    const p = new URLSearchParams();
    if (params?.actor) p.set("actor", params.actor);
    if (params?.action) p.set("action", params.action);
    if (params?.entity) p.set("entity", params.entity);
    if (params?.limit) p.set("limit", String(params.limit));
    if (params?.offset) p.set("offset", String(params.offset));
    const qs = p.toString();
    return api.get<AuditLogResponse>(`/admin/audit-logs${qs ? `?${qs}` : ""}`);
  },
  listAgentRuns: (params?: { client_id?: string; agent?: string; status?: string; limit?: number; offset?: number }) => {
    const p = new URLSearchParams();
    if (params?.client_id) p.set("client_id", params.client_id);
    if (params?.agent) p.set("agent", params.agent);
    if (params?.status) p.set("status", params.status);
    if (params?.limit) p.set("limit", String(params.limit));
    if (params?.offset) p.set("offset", String(params.offset));
    const qs = p.toString();
    return api.get<AgentRunItem[]>(`/admin/agent-runs${qs ? `?${qs}` : ""}`);
  },
  getSpend: () => api.get<AdminSpendResponse>("/admin/spend"),
  getEngineStatus: () => api.get<EngineStatusItem[]>("/admin/engine-status"),
  previewReparse: (clientId?: string, engine?: string) =>
    api.post<ActionPreviewPayload>("/admin/reparse?dry_run=true", { client_id: clientId, engine }),
  triggerReparse: (clientId?: string, engine?: string) =>
    api.post<{ status: string; count: number }>("/admin/reparse", { client_id: clientId, engine }),
  listBillingLimits: () =>
    api.get<
      Array<{
        client_id: string;
        client_name: string;
        primary_domain: string;
        active_prompts: number;
        configured: boolean;
        billing_limits: {
          max_prompts: number;
          max_monthly_spend_usd: number;
          max_runs_per_day: number;
        };
      }>
    >("/admin/billing-limits"),
  getBillingLimits: (clientId: string) =>
    api.get<{
      client_id: string;
      client_name: string;
      configured: boolean;
      billing_limits: {
        max_prompts: number;
        max_monthly_spend_usd: number;
        max_runs_per_day: number;
      };
    }>(`/admin/clients/${clientId}/billing-limits`),
  previewUpdateBillingLimits: (
    clientId: string,
    limits: { max_prompts?: number; max_monthly_spend_usd?: number; max_runs_per_day?: number }
  ) =>
    api.patch<ActionPreviewPayload>(`/admin/clients/${clientId}/billing-limits?dry_run=true`, limits),
  updateBillingLimits: (
    clientId: string,
    limits: { max_prompts?: number; max_monthly_spend_usd?: number; max_runs_per_day?: number }
  ) =>
    api.patch<{
      client_id: string;
      before_limits?: { max_prompts: number; max_monthly_spend_usd: number; max_runs_per_day: number };
      billing_limits: { max_prompts: number; max_monthly_spend_usd: number; max_runs_per_day: number };
    }>(`/admin/clients/${clientId}/billing-limits`, limits),
  listModelReleases: (engine?: string) =>
    api.get<ModelReleaseEventItem[]>(`/admin/model-releases${engine ? `?engine=${engine}` : ""}`),
  getModelDriftSummary: (clientId?: string) =>
    api.get<ModelDriftSummary>(`/admin/model-releases/summary${clientId ? `?client_id=${clientId}` : ""}`),
  checkModelReleases: (customCandidates?: Array<{ engine: string; model_label: string; source_url?: string }>) =>
    api.post<{ newly_detected: ModelReleaseEventItem[]; total_events: number }>("/admin/model-releases/check", {
      custom_candidates: customCandidates,
    }),
  previewRebaselinePrompts: (data?: { engine?: string; client_id?: string; prompt_ids?: string[] }) =>
    api.post<ActionPreviewPayload>("/admin/model-releases/rebaseline?dry_run=true", data ?? {}),
  rebaselinePrompts: (data?: { engine?: string; client_id?: string; prompt_ids?: string[] }) =>
    api.post<{ status: string; updated_prompts: number }>("/admin/model-releases/rebaseline", data ?? {}),
  previewRebaselineForRelease: (releaseId: string) =>
    api.post<ActionPreviewPayload>(`/admin/model-releases/${releaseId}/rebaseline?dry_run=true`, {}),
  rebaselineForRelease: (releaseId: string) =>
    api.post<{ status: string; updated_prompts: number }>(`/admin/model-releases/${releaseId}/rebaseline`, {}),
  getDaemonStatus: () => api.get<DaemonStatus>("/admin/daemon/status"),
  previewDaemon: (tasks?: string[]) =>
    api.post<ActionPreviewPayload>("/admin/daemon/trigger?dry_run=true", { tasks }),
  triggerDaemon: (tasks?: string[]) =>
    api.post<{ cycle_status: string; executed_at: string; tasks: Record<string, unknown> }>("/admin/daemon/trigger", {
      tasks,
    }),
  getMaintenanceTables: () => api.get<Record<string, number>>("/admin/maintenance/tables"),
  previewPrune: (params?: {
    failed_answers_days?: number;
    historical_answers_days?: number;
    agent_runs_days?: number;
    audit_logs_days?: number;
    client_id?: string;
  }) => api.post<ActionPreviewPayload>("/admin/maintenance/prune?dry_run=true", params ?? {}),
  pruneMaintenanceData: (params?: {
    failed_answers_days?: number;
    historical_answers_days?: number;
    agent_runs_days?: number;
    audit_logs_days?: number;
    client_id?: string;
  }) => api.post<MaintenancePruneResponse>("/admin/maintenance/prune", params ?? {}),
};

export interface ModelReleaseEventItem {
  id: string;
  engine: string;
  model_label: string;
  detected_at?: string;
  source_url?: string;
}

export interface ModelDriftSummary {
  total_active_prompts: number;
  never_baselined_prompts: number;
  baselined_prompts: number;
  recent_releases_count: number;
  has_unbaselined_drift: boolean;
  latest_release?: ModelReleaseEventItem;
}

export interface DaemonStatus {
  status: string;
  uptime_seconds: number;
  started_at: string;
  last_run: Record<string, string>;
  task_counts: Record<string, number>;
  last_errors: Record<string, string>;
  queue_depth: number;
  supported_tasks: string[];
}

export interface MaintenancePruneResponse {
  pruned_failed_answers: number;
  pruned_historical_answers: number;
  pruned_agent_runs: number;
  pruned_audit_logs: number;
  total_pruned: number;
  retention_cutoffs: Record<string, string>;
}

export interface ExecutiveReportItem {
  id: string;
  client_id: string;
  title: string;
  report_type: string;
  metrics_summary: Record<string, unknown>;
  storage_url?: string;
  created_at?: string;
}

export const reportsApi = {
  generate: (clientId: string, data?: { title?: string; report_type?: string }) =>
    api.post<ExecutiveReportItem>(`/reports/${clientId}/generate`, data ?? {}),
  list: (clientId: string) =>
    api.get<ExecutiveReportItem[]>(`/reports/${clientId}`),
  exportUrl: (reportId: string, format: "html" | "json" = "html") =>
    `${API_BASE}/api/v1/reports/${reportId}/export?format=${format}`,
  exportHtml: async (reportId: string): Promise<void> => {
    const res = await apiFetch(`/reports/${reportId}/export?format=html`);
    const html = await res.text();
    const blob = new Blob([html], { type: "text/html;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    window.open(url, "_blank");
  },
};

export interface SearchSummary {
  client_id: string;
  days: number;
  date_from?: string;
  date_to?: string;
  connected?: boolean;
  gsc_connected?: boolean;
  ga4_connected?: boolean;
  total_clicks: number;
  total_impressions: number;
  average_ctr: number;
  average_position: number;
  total_aio_impressions: number;
  total_sessions: number;
  total_ai_sessions: number;
  ai_session_share_pct: number;
  ai_engaged_sessions: number;
  ai_conversions: number;
  estimated_referral_value_usd: number;
  is_synthetic?: boolean;
  data_source?: string;
  attribution_disclaimer: string;
}

export interface SearchTimeseriesPoint {
  day: string;
  clicks: number;
  impressions: number;
  aio_impressions: number;
  ai_sessions: number;
  total_sessions: number;
  published_count?: number;
  published_titles?: string[];
}

export interface AIReferrerBreakdown {
  source: string;
  engine: string;
  sessions: number;
  engaged_sessions: number;
  conversions: number;
  share_of_ai_pct: number;
}

export interface TopSearchQuery {
  query: string;
  page?: string | null;
  clicks: number;
  impressions: number;
  position: number;
  is_tracked_prompt: boolean;
  prompt_id?: string | null;
}

export interface AIReferralRuleItem {
  id: string;
  client_id?: string | null;
  engine: string;
  pattern: string;
  is_enabled: boolean;
  is_override: boolean;
}

export interface GA4Diagnostic {
  code: string;
  title: string;
  reason: string;
  fix_steps: string[];
  action_url?: string | null;
  secondary_url?: string | null;
  service_account_email?: string | null;
}

export interface GA4CheckItem {
  key: string;
  label: string;
  status: string;
  detail: string;
}

export interface GA4TestResult {
  status: string;
  client_id: string;
  property_id?: string | null;
  auth_mode?: string | null;
  service_account_email?: string | null;
  accessible_properties_count: number;
  checks: GA4CheckItem[];
  diagnosis?: GA4Diagnostic | null;
  api_calls_made: number;
  receipt: {
    action: string;
    status: string;
    property_id?: string | null;
    passed_checks: string[];
    failed_checks: string[];
    diagnosis_code?: string | null;
    api_calls_made: number;
    timestamp: string;
  };
}

export interface IntegrationStatus {
  provider: string;
  optional?: boolean;
  account_ref?: string | null;
  account_label?: string | null;
  status: string;
  auth_mode?: string;
  auth_status?: string;
  service_account_email?: string | null;
  env_service_account_available?: boolean;
  oauth_configured?: boolean;
  token_expires_at?: string | null;
  last_synced_at?: string | null;
  sync_status: string;
  sync_error?: string | null;
  ga4_diagnostic?: GA4Diagnostic | null;
  is_synthetic?: boolean;
  testing_mode_note?: string;
}

export interface GooglePropertiesResponse {
  gsc_properties: { site_url: string; permission_level: string }[];
  ga4_properties: { property_id: string; display_name: string; account_name: string }[];
  gsc_error?: string | null;
  ga4_error?: string | null;
  ga4_diagnostic?: GA4Diagnostic | null;
}

export interface SearchSyncResponse {
  status: string;
  client_id: string;
  synced_days: number;
  date_from?: string;
  date_to?: string;
  gsc_daily_rows?: number;
  gsc_query_rows?: number;
  ga4_rows?: number;
  gsc_rows_synced?: number;
  ga4_rows_synced?: number;
  total_rows_synced?: number;
  api_calls_made?: number;
  is_synthetic?: boolean;
  data_source?: string;
  errors?: string[];
  last_synced_at?: string;
  receipt?: {
    client_id: string;
    window: string;
    rows: { gsc_daily: number; gsc_query_daily: number; ga4_daily: number };
    api_calls_made: number;
    is_synthetic: boolean;
    errors: string[];
  };
}

export const searchAnalyticsApi = {
  getSummary: (clientId: string, days: number = 30) =>
    api.get<SearchSummary>(`/clients/${clientId}/analytics/search/summary?days=${days}`),
  getTimeseries: (clientId: string, days: number = 30) =>
    api.get<SearchTimeseriesPoint[]>(`/clients/${clientId}/analytics/search/timeseries?days=${days}`),
  getAIReferrals: (clientId: string, days: number = 30) =>
    api.get<AIReferrerBreakdown[]>(`/clients/${clientId}/analytics/search/ai-referrals?days=${days}`),
  getQueries: (clientId: string, days: number = 30, limit: number = 25) =>
    api.get<TopSearchQuery[]>(`/clients/${clientId}/analytics/search/queries?days=${days}&limit=${limit}`),
  getAIRules: (clientId: string) =>
    api.get<AIReferralRuleItem[]>(`/clients/${clientId}/analytics/search/ai-referral-rules`),
  upsertAIRule: (clientId: string, body: { engine: string; pattern: string; is_enabled: boolean }) =>
    api.put<AIReferralRuleItem>(`/clients/${clientId}/analytics/search/ai-referral-rules`, body),
  deleteAIRule: (clientId: string, ruleId: string) =>
    api.delete<{ status: string }>(`/clients/${clientId}/analytics/search/ai-referral-rules/${ruleId}`),
  previewSyncNow: (clientId: string, days: number = 14) =>
    api.post<ActionPreviewPayload>(`/clients/${clientId}/analytics/search/sync-now?days=${days}&dry_run=true`, {}),
  syncNow: (clientId: string, days: number = 14) =>
    api.post<SearchSyncResponse>(`/clients/${clientId}/analytics/search/sync-now?days=${days}`, {}),
};

export const integrationsApi = {
  getStatus: (clientId: string) =>
    api.get<IntegrationStatus[]>(`/clients/${clientId}/integrations/status`),
  connectServiceAccount: (
    clientId: string,
    body: { use_env?: boolean; service_account_json?: string; providers?: string[] },
  ) =>
    api.post<{
      status: string;
      auth_mode: string;
      service_account_email: string;
      providers: string[];
      instructions: string;
    }>(`/clients/${clientId}/integrations/service-account`, body),
  startOAuth: (clientId: string, redirectUri?: string) =>
    api.get<{ authorize_url: string; state: string; scopes: string[]; testing_mode_note: string }>(
      `/clients/${clientId}/integrations/oauth/start${redirectUri ? `?redirect_uri=${encodeURIComponent(redirectUri)}` : ""}`,
    ),
  completeOAuth: (
    clientId: string,
    body: { provider?: string; auth_code: string; redirect_uri?: string; state?: string },
  ) =>
    api.post<{ status: string; auth_mode: string; providers: string[]; testing_mode_note: string }>(
      `/clients/${clientId}/integrations/oauth/callback`,
      body,
    ),
  listProperties: (clientId: string, provider: string = "all") =>
    api.get<GooglePropertiesResponse>(`/clients/${clientId}/integrations/properties?provider=${provider}`),
  previewTestGa4: (clientId: string, propertyId?: string) =>
    api.post<ActionPreviewPayload>(
      `/clients/${clientId}/integrations/ga4/test?dry_run=true`,
      propertyId ? { property_id: propertyId } : {},
    ),
  testGa4: (clientId: string, propertyId?: string) =>
    api.post<GA4TestResult>(
      `/clients/${clientId}/integrations/ga4/test`,
      propertyId ? { property_id: propertyId } : {},
    ),
  selectProperty: (
    clientId: string,
    body: {
      provider: string;
      account_ref: string;
      account_label?: string;
      run_backfill?: boolean;
      backfill_days?: number;
    },
  ) =>
    api.post<{
      status: string;
      provider: string;
      account_ref: string;
      account_label: string;
      auth_mode: string;
      backfill?: SearchSyncResponse | null;
    }>(`/clients/${clientId}/integrations/select-property`, body),
  disconnect: (clientId: string, provider: string) =>
    api.delete<{ status: string; provider: string }>(`/clients/${clientId}/integrations/${provider}`),
  connectDemo: (clientId: string) =>
    api.post<{ status: string; details: Record<string, unknown> }>(`/clients/${clientId}/integrations/connect-demo`, {}),
};

