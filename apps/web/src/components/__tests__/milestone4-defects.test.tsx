import { Suspense } from "react";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi, beforeEach } from "vitest";
import ClientSettingsPage from "../../app/(portal)/portal/settings/page";
import SettingsSection from "../sections/SettingsSection";
import ContentWorkspacePage from "../../app/(ops)/ops/content/[id]/page";
import {
  adminApi,
  clients,
  contentApi,
  portalApi,
  publishingApi,
  type AdminSpendResponse,
  type ClientSummary,
  type ContentItem,
  type PortalMe,
  type PortalSettings,
} from "../../lib/api";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
  usePathname: () => "/portal/settings",
  useParams: () => ({ id: "item-1" }),
}));

vi.mock("../../lib/api", async () => {
  const actual = await vi.importActual<typeof import("../../lib/api")>("../../lib/api");
  return {
    ...actual,
    getDefaultClientId: vi.fn().mockResolvedValue("c1"),
    getSelectedClientId: vi.fn().mockReturnValue("c1"),
    portalApi: {
      ...actual.portalApi,
      getMe: vi.fn(),
      getSettings: vi.fn(),
    },
    adminApi: {
      ...actual.adminApi,
      listUsers: vi.fn(),
      listAuditLogs: vi.fn(),
      getSpend: vi.fn(),
      listAgentRuns: vi.fn(),
      getEngineStatus: vi.fn(),
      listModelReleases: vi.fn(),
      getModelDriftSummary: vi.fn(),
      getDaemonStatus: vi.fn(),
      getMaintenanceTables: vi.fn(),
      listBillingLimits: vi.fn(),
      previewUpdateBillingLimits: vi.fn(),
      updateBillingLimits: vi.fn(),
    },
    clients: {
      ...actual.clients,
      list: vi.fn(),
    },
    contentApi: {
      ...actual.contentApi,
      getItem: vi.fn(),
      verifyClaim: vi.fn(),
      actionApproval: vi.fn(),
      previewActionApproval: vi.fn(),
    },
    publishingApi: {
      ...actual.publishingApi,
      listPublications: vi.fn(),
    },
  };
});

describe("Milestone 4 known audit defects", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("masks the portal bearer key by default, reveals on toggle, and copies real value via clipboard", async () => {
    const clientUuid = "12345678-90ab-cdef-1234-567890abcdef";
    const mePayload: PortalMe = {
      user_id: "u1",
      email: "client@example.com",
      role: "client_approver",
      active_client_id: clientUuid,
      active_client_name: "Acme Robotics",
      is_preview: false,
      clients: [],
    };
    vi.mocked(portalApi.getMe).mockResolvedValue(mePayload);
    const settingsPayload: PortalSettings = {
      client_id: clientUuid,
      name: "Acme Robotics",
      primary_domain: "acmerobotics.example",
      industry: "Automation",
      status: "active",
      voice: "Analytical",
      positioning: null,
      products_count: 1,
      proof_points_count: 3,
      banned_claims_count: 1,
      publish_targets: [],
      competitor_domains: [],
    };
    vi.mocked(portalApi.getSettings).mockResolvedValue(settingsPayload);

    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText },
      configurable: true,
    });

    render(<ClientSettingsPage />);

    const keyBox = await screen.findByTestId("bearer-api-key-value");
    expect(keyBox.textContent).toContain("••••••••");
    expect(keyBox.textContent).not.toContain("1234567890abcdef");

    fireEvent.click(screen.getByRole("button", { name: /Reveal Bearer API key/i }));
    expect(keyBox.textContent).toBe("fn_edge_1234567890abcdef12345678");

    fireEvent.click(screen.getByRole("button", { name: /Copy Bearer API key/i }));
    await waitFor(() => {
      expect(writeText).toHaveBeenCalledWith("fn_edge_1234567890abcdef12345678");
      expect(screen.getByText("Copied")).toBeInTheDocument();
    });

    // If clipboard rejects and fallback fails, Copied is NOT shown and alert is displayed
    writeText.mockRejectedValueOnce(new Error("denied"));
    document.execCommand = vi.fn().mockReturnValue(false);
    fireEvent.click(screen.getByRole("button", { name: /Hide Bearer API key/i }));
    expect(keyBox.textContent).toContain("••••••••");
    fireEvent.click(screen.getByRole("button", { name: /Copy Bearer API key/i }));
    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/Clipboard access was blocked/i);
    });
  });

  it("reads and updates real saved billing_limits in Settings Safety Caps with preview and receipt", async () => {
    vi.mocked(adminApi.listUsers).mockResolvedValue([]);
    const acmeClient: ClientSummary = {
      id: "c1",
      name: "Acme Co",
      primary_domain: "acme.example",
      status: "active",
      is_demo: false,
      derived_status: "active",
      setup_progress: 7,
      setup_total: 7,
      checklist: [],
      last_collection_at: null,
      visibility_pct: 50,
      open_issues: 0,
      pending_approvals: 0,
      active_prompts: 18,
    };
    vi.mocked(clients.list).mockResolvedValue([acmeClient]);
    vi.mocked(adminApi.listAuditLogs).mockResolvedValue({ items: [], total: 0 });
    const spendPayload: AdminSpendResponse = {
      total_spend_usd: 12.5,
      spend_30d_usd: 4.2,
      total_tokens_in: 100,
      total_tokens_out: 50,
      total_runs: 2,
      by_agent: [],
      by_model: [],
      by_client: [],
    };
    vi.mocked(adminApi.getSpend).mockResolvedValue(spendPayload);
    vi.mocked(adminApi.listAgentRuns).mockResolvedValue([]);
    vi.mocked(adminApi.getEngineStatus).mockResolvedValue([]);
    vi.mocked(adminApi.listModelReleases).mockResolvedValue([]);
    vi.mocked(adminApi.getModelDriftSummary).mockResolvedValue({
      total_active_prompts: 1,
      never_baselined_prompts: 0,
      baselined_prompts: 1,
      recent_releases_count: 0,
      has_unbaselined_drift: false,
    });
    vi.mocked(adminApi.getDaemonStatus).mockResolvedValue({
      status: "idle",
      uptime_seconds: 100,
      started_at: "2026-12-08T00:00:00Z",
      last_run: {},
      task_counts: {},
      last_errors: {},
      queue_depth: 0,
      supported_tasks: [],
    });
    vi.mocked(adminApi.getMaintenanceTables).mockResolvedValue({});
    vi.mocked(adminApi.listBillingLimits).mockResolvedValue([
      {
        client_id: "c1",
        client_name: "Acme Co",
        primary_domain: "acme.example",
        active_prompts: 18,
        configured: true,
        billing_limits: {
          max_prompts: 2500,
          max_monthly_spend_usd: 750,
          max_runs_per_day: 120,
        },
      },
    ]);
    vi.mocked(adminApi.previewUpdateBillingLimits).mockResolvedValue({
      dry_run: true,
      action_key: "admin.update_billing_limits",
      title: "Update safety caps for Acme Co",
      kind: "DO",
      summary: "Saves updated prompt, monthly LLM spend, and daily run limits.",
      what_will_happen: ["Active prompt cap: 2500 -> 3000 prompts"],
      what_will_not_change: ["Will NOT charge any card"],
      counts: { max_prompts: 3000 },
      estimated_api_calls: 0,
      estimated_cost_usd: 0,
      estimated_seconds: 1,
      publishes_externally: false,
      reversible: true,
      reversibility_note: "Reversible",
      warnings: [],
    });
    vi.mocked(adminApi.updateBillingLimits).mockResolvedValue({
      client_id: "c1",
      before_limits: { max_prompts: 2500, max_monthly_spend_usd: 750, max_runs_per_day: 120 },
      billing_limits: { max_prompts: 3000, max_monthly_spend_usd: 750, max_runs_per_day: 120 },
    });

    render(<SettingsSection />);

    expect(await screen.findByText("$750.00 / mo")).toBeInTheDocument();
    expect(screen.getByText("2,500 Prompts")).toBeInTheDocument();
    expect(screen.getByText("120 Runs / day")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Edit Caps/i }));
    const spinbuttons = screen.getAllByRole("spinbutton");
    expect((spinbuttons[0] as HTMLInputElement).value).toBe("2500");
    expect((spinbuttons[1] as HTMLInputElement).value).toBe("750");

    fireEvent.change(spinbuttons[0], { target: { value: "3000" } });
    fireEvent.click(screen.getByRole("button", { name: /^DO Update Caps$/i }));

    await waitFor(() => {
      expect(adminApi.previewUpdateBillingLimits).toHaveBeenCalledWith("c1", {
        max_prompts: 3000,
        max_monthly_spend_usd: 750,
        max_runs_per_day: 120,
      });
    });

    fireEvent.click(screen.getByRole("button", { name: /Confirm & run/i }));
    await waitFor(() => {
      expect(adminApi.updateBillingLimits).toHaveBeenCalled();
      expect(screen.getByText(/Safety Caps Updated/i)).toBeInTheDocument();
    });
  });

  it("blocks content approval until claims are verified via the persisted claim API", async () => {
    const baseItem: ContentItem = {
      id: "item-1",
      client_id: "c1",
      brief_id: null,
      type: "article",
      slug: "enterprise-ai",
      title: "Enterprise AI Guide",
      status: "in_review",
      current_version_id: "ver-1",
      versions: [
        {
          id: "ver-1",
          version_no: 1,
          title: "Enterprise AI Guide",
          author_kind: "agent",
          word_count: 4,
          reading_time_min: 1,
          created_at: "2026-12-08T09:00:00Z",
          approval_status: "pending",
        },
      ],
      prompts: [],
      publications: [],
      decay_score: 0,
      created_at: "2026-12-08T09:00:00Z",
      current_version: {
        id: "ver-1",
        content_item_id: "item-1",
        version_no: 1,
        title: "Enterprise AI Guide",
        body_md: "# Guide\n\nFact 1.",
        body_html: null,
        jsonld: {},
        meta: {},
        author_kind: "agent",
        word_count: 4,
        reading_time_min: 1,
        created_at: "2026-12-08T09:00:00Z",
        approval_id: "appr-1",
        approval_status: "pending",
        claims: [
          { claim: "Cuts deploy time by 35%", source: "Case Study", status: "unverified" },
        ],
      },
    };
    vi.mocked(contentApi.getItem).mockResolvedValue(baseItem);
    vi.mocked(publishingApi.listPublications).mockResolvedValue([]);
    vi.mocked(contentApi.verifyClaim).mockResolvedValue({
      status: "updated",
      item_id: "item-1",
      version_id: "ver-1",
      claim_index: 0,
      previous_status: "unverified",
      new_status: "verified",
      verified_by: "operator@footnote.dev",
      verified_at: "2026-12-08T10:00:00Z",
      verification_note: "Confirmed against Q3 benchmark PDF",
      unverified_remaining: 0,
      claim: { claim: "Cuts deploy time by 35%", status: "verified", verified_by: "operator@footnote.dev" },
      claims: [{ claim: "Cuts deploy time by 35%", status: "verified", verified_by: "operator@footnote.dev" }],
    });

    await act(async () => {
      render(
        <Suspense fallback={null}>
          <ContentWorkspacePage params={Promise.resolve({ id: "item-1" })} />
        </Suspense>
      );
    });

    const gateBtn = await screen.findByRole("button", { name: /Review Signoff Gate \(1 unverified\)/i });
    fireEvent.click(gateBtn);
    expect(screen.getByText(/Approval blocked: 1 unverified claim\(s\)/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^DO Approve Draft for Publishing$/i })).toBeDisabled();

    fireEvent.click(screen.getByRole("button", { name: /Go to Claims & Grounding tab/i }));
    fireEvent.click(screen.getByRole("button", { name: /Verify Claim/i }));
    fireEvent.click(screen.getByRole("button", { name: /Persist Claim Verification/i }));

    await waitFor(() => {
      expect(contentApi.verifyClaim).toHaveBeenCalledWith(
        "c1",
        "item-1",
        "ver-1",
        0,
        expect.objectContaining({ decision: "verify" })
      );
      expect(screen.getByText(/Claim #1 Verified/i)).toBeInTheDocument();
    });
  });
});
