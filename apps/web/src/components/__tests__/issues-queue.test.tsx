import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import IssuesQueue from "../IssuesQueue";
import { fixApi } from "../../lib/api";

vi.mock("../../lib/api", async () => {
  const actual = await vi.importActual<typeof import("../../lib/api")>("../../lib/api");
  return {
    ...actual,
    fixApi: {
      issues: vi.fn(),
      previewApply: vi.fn(),
      apply: vi.fn(),
      previewDraft: vi.fn(),
      draft: vi.fn(),
      previewVerify: vi.fn(),
      verify: vi.fn(),
      mark: vi.fn(),
    },
  };
});

describe("Milestone 2 Unified IssuesQueue", () => {
  it("renders DO Fix now, DRAFT dev fix without 'Fix now', plain unfixable notice, and reason-gated Mark", async () => {
    vi.mocked(fixApi.issues).mockResolvedValue({
      client_id: "c1",
      total: 4,
      unresolved: 4,
      issues: [
        {
          issue_key: "audit_finding:f1",
          source_type: "audit_finding",
          source_id: "f1",
          audit_id: "a1",
          prompt_id: null,
          content_item_id: null,
          impact_score: 96,
          severity: "critical",
          category: "schema",
          rule_or_type: "missing_json_ld",
          status: "open",
          what_wrong: "missing json ld: No JSON-LD structured data",
          why_matters: "Answer engines rely on structured JSON-LD to verify your organization.",
          evidence: ["URL: https://acme.test/"],
          url: "https://acme.test/",
          owner: "client_dev",
          owner_label: "Client Developer",
          remediation_mode: "draft",
          action_label: "Generate fix for client developer",
          cannot_fix_reason: "Footnote does not have write access to the client website.",
          verify_supported: true,
          verification_result: null,
          verification_detail: null,
          verified_at: null,
          ignore_reason: null,
          manual_override: false,
          manual_override_reason: null,
          proof_runs: [],
          target_href: "/ops/fix#issues",
        },
        {
          issue_key: "gap:g1",
          source_type: "gap",
          source_id: "g1",
          audit_id: null,
          prompt_id: "p1",
          content_item_id: null,
          impact_score: 78,
          severity: "high",
          category: "visibility_gap",
          rule_or_type: "slipped",
          status: "open",
          what_wrong: "Slipped: Best widgets",
          why_matters: "Dropped out of AI answers in the last 7 days.",
          evidence: ["Prompt: Best widgets"],
          url: null,
          owner: "agency_ops",
          owner_label: "Agency Ops",
          remediation_mode: "do",
          action_label: "Create brief for this gap",
          cannot_fix_reason: null,
          verify_supported: true,
          verification_result: null,
          verification_detail: null,
          verified_at: null,
          ignore_reason: null,
          manual_override: false,
          manual_override_reason: null,
          proof_runs: [],
          target_href: "/ops/visibility#gaps",
        },
        {
          issue_key: "failed_run:p1:chatgpt",
          source_type: "failed_run",
          source_id: "p1:chatgpt",
          audit_id: null,
          prompt_id: "p1",
          content_item_id: null,
          impact_score: 78,
          severity: "high",
          category: "collection",
          rule_or_type: "failed_collection",
          status: "open",
          what_wrong: "Failed chatgpt collection run",
          why_matters: "Excluded from visibility calculations until collected.",
          evidence: ["Engine: chatgpt"],
          url: null,
          owner: "platform",
          owner_label: "Platform (Footnote)",
          remediation_mode: "do",
          action_label: "Fix now",
          cannot_fix_reason: null,
          verify_supported: true,
          verification_result: null,
          verification_detail: null,
          verified_at: null,
          ignore_reason: null,
          manual_override: false,
          manual_override_reason: null,
          proof_runs: [],
          target_href: "/ops/prompts/p1",
        },
        {
          issue_key: "integration:gsc",
          source_type: "integration",
          source_id: "gsc",
          audit_id: null,
          prompt_id: null,
          content_item_id: null,
          impact_score: 25,
          severity: "low",
          category: "integration",
          rule_or_type: "gsc_not_connected",
          status: "open",
          what_wrong: "Google Search Console not connected",
          why_matters: "Separates real search traffic from synthetic data.",
          evidence: ["Provider: gsc"],
          url: null,
          owner: "client_external",
          owner_label: "Client / Google Account",
          remediation_mode: "cannot_fix",
          action_label: null,
          cannot_fix_reason: "Requires manual Google OAuth authorization.",
          verify_supported: false,
          verification_result: null,
          verification_detail: null,
          verified_at: null,
          ignore_reason: null,
          manual_override: false,
          manual_override_reason: null,
          proof_runs: [],
          target_href: "/ops/results#search",
        },
      ],
    });

    render(<IssuesQueue clientId="c1" />);

    await waitFor(() => {
      expect(screen.getByText("missing json ld: No JSON-LD structured data")).toBeInTheDocument();
    });

    expect(screen.getByText("Generate fix for client developer")).toBeInTheDocument();
    expect(screen.getByText("Create brief for this gap")).toBeInTheDocument();
    expect(screen.getByText("Fix now")).toBeInTheDocument();
    expect(screen.getByText("Requires manual Google OAuth authorization.")).toBeInTheDocument();
    expect(screen.getAllByText("Verify this fix")).toHaveLength(3);

    // Clicking "Mark as ignored" prompts for required reason before Save enables
    fireEvent.click(screen.getByRole("button", { name: "Mark as ignored" }));
    const saveBtn = screen.getByRole("button", { name: "Save status" });
    expect(saveBtn).toBeDisabled();

    fireEvent.change(screen.getByPlaceholderText(/Enter concrete reason/i), {
      target: { value: "Deferred to redesign" },
    });
    expect(saveBtn).toBeEnabled();

    // Gap exposes manual override only after opening Manual override toggle
    expect(screen.queryByRole("button", { name: "Mark as won (manual override)" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Manual override" }));
    expect(screen.getByRole("button", { name: "Mark as won (manual override)" })).toBeInTheDocument();
  });
});
