import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import CommandPalette from "../CommandPalette";
import { OPS_PRIMARY_NAV, OPS_UTILITY_NAV } from "../../app/(ops)/OpsSidebar";
import TodayPage from "../../app/(ops)/ops/page";
import { contentApi, fixApi, websites } from "../../lib/api";

const mockPush = vi.fn();

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: mockPush }),
  usePathname: () => "/ops",
  useParams: () => ({ id: "c1" }),
}));

vi.mock("../../lib/api", async () => {
  const actual = await vi.importActual<typeof import("../../lib/api")>("../../lib/api");
  return {
    ...actual,
    websites: {
      ...actual.websites,
      list: vi.fn(),
      dashboard: vi.fn(),
    },
    fixApi: {
      ...actual.fixApi,
      issues: vi.fn(),
    },
    contentApi: {
      ...actual.contentApi,
      pipeline: vi.fn(),
    },
  };
});

describe("Milestone 3 IA, Command Palette, and Today View", () => {
  it("exposes exact 7 top-level navigation items", () => {
    const all = [...OPS_PRIMARY_NAV, ...OPS_UTILITY_NAV];
    expect(all.map((i) => i.label)).toEqual([
      "Today",
      "Visibility",
      "Fix",
      "Content",
      "Results",
      "Websites",
      "Settings",
    ]);
  });

  it("opens CommandPalette on Ctrl+K, filters entries, and navigates", () => {
    mockPush.mockClear();
    render(<CommandPalette />);
    fireEvent.keyDown(window, { key: "k", ctrlKey: true });

    const input = screen.getByPlaceholderText(/Jump to any page/i);
    expect(input).toBeInTheDocument();

    fireEvent.change(input, { target: { value: "Manage Client Safety Caps" } });
    expect(screen.getByText("Manage Client Safety Caps")).toBeInTheDocument();

    fireEvent.keyDown(input, { key: "Enter" });
    expect(mockPush).toHaveBeenCalledWith("/ops/settings#caps");
  });

  it("renders Today 5-stage core loop tracker, single next action, and triage panels", async () => {
    vi.mocked(websites.list).mockResolvedValue([
      {
        id: "c1",
        name: "Acme Co",
        primary_domain: "acme.example",
        status: "active",
        is_demo: false,
        derived_status: "onboarding",
        setup_progress: 6,
        setup_total: 7,
        checklist: [],
        last_collection_at: null,
        visibility_pct: 0.42,
        open_issues: 3,
        pending_approvals: 1,
        active_prompts: 25,
      },
    ]);
    vi.mocked(websites.dashboard).mockResolvedValue({
      client_id: "c1",
      client_name: "Acme Co",
      status: "onboarding",
      setup: {
        client_id: "c1",
        status: "onboarding",
        progress: 6,
        total: 7,
        items: [
          {
            key: "publish_target",
            label: "Publish target",
            why: "Connect CMS",
            done: false,
            detail: "missing",
            href: "/ops/websites/c1#step-publishing",
          },
        ],
      },
      kpis: {
        visibility: { value: 0.42, current: 10, base: 24, prior_value: null, prior_current: null, prior_base: null, formula: "x" },
        mention_rate: { value: 0.42, current: 10, base: 24, prior_value: null, prior_current: null, prior_base: null, formula: "x" },
        linked_rate: { value: 0.2, current: 5, base: 24, prior_value: null, prior_current: null, prior_base: null, formula: "x" },
        citation_share: { value: 0.3, current: 6, base: 20, prior_value: null, prior_current: null, prior_base: null, formula: "x" },
        share_of_voice: { value: 0.5, current: 10, base: 20, prior_value: null, prior_current: null, prior_base: null, formula: "x" },
        open_gaps: 2,
        pending_approvals: 1,
        runs_7d: 24,
        failed_7d: 0,
        collection_health: 1,
        last_collection_at: "2026-12-07T00:00:00Z",
        last_audit_score: 78,
        last_audit_at: "2026-12-07T00:00:00Z",
        data_source: "collected",
        engine_providers_configured: ["chatgpt"],
      },
      needs_attention: [],
      recent_wins: [],
      correlation_note: "Correlational",
    });
    vi.mocked(fixApi.issues).mockResolvedValue({ client_id: "c1", total: 0, unresolved: 0, issues: [] });
    vi.mocked(contentApi.pipeline).mockResolvedValue({ columns: [] });

    render(<TodayPage />);

    await waitFor(() => {
      expect(screen.getByText("Setup 6/7: connect a publishing target")).toBeInTheDocument();
    });

    expect(screen.getByText("1. Track")).toBeInTheDocument();
    expect(screen.getByText("2. Diagnose")).toBeInTheDocument();
    expect(screen.getByText("3. Create")).toBeInTheDocument();
    expect(screen.getByText("4. Publish")).toBeInTheDocument();
    expect(screen.getByText("5. Prove")).toBeInTheDocument();
    expect(screen.getByText("Top 5 Open Issues")).toBeInTheDocument();
    expect(screen.getByText("Pending Approvals")).toBeInTheDocument();
    expect(screen.getByText("Last Collection Result")).toBeInTheDocument();
    expect(screen.getByText("Recent Wins")).toBeInTheDocument();
  });
});
