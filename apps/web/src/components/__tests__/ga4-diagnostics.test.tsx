import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import GoogleConnectPanel from "../GoogleConnectPanel";
import { integrationsApi } from "../../lib/api";

vi.mock("../../lib/api", async () => {
  const actual = await vi.importActual<typeof import("../../lib/api")>("../../lib/api");
  return {
    ...actual,
    integrationsApi: {
      ...actual.integrationsApi,
      getStatus: vi.fn(),
      previewTestGa4: vi.fn(),
      testGa4: vi.fn(),
    },
  };
});

describe("GoogleConnectPanel (Milestone 1 optional GA4 + diagnostics)", () => {
  it("shows 'Not connected (optional)' for GA4 when GSC is connected, and renders GA4 diagnosis + Test receipt", async () => {
    vi.mocked(integrationsApi.getStatus).mockResolvedValue([
      {
        provider: "gsc",
        optional: false,
        account_ref: "sc-domain:northwind.example",
        account_label: "sc-domain:northwind.example",
        status: "active",
        auth_mode: "service_account",
        auth_status: "connected",
        service_account_email: "sa@northwind.iam.gserviceaccount.com",
        sync_status: "completed",
      },
      {
        provider: "ga4",
        optional: true,
        account_ref: null,
        account_label: null,
        status: "disconnected",
        auth_mode: "service_account",
        auth_status: "disconnected",
        service_account_email: "sa@northwind.iam.gserviceaccount.com",
        sync_status: "idle",
      },
    ]);
    vi.mocked(integrationsApi.previewTestGa4).mockResolvedValue({
      dry_run: true,
      action_key: "integrations.test_ga4",
      title: "Test GA4 Access & Diagnose Property",
      kind: "DO",
      summary: "Runs 2 read-only GA4 checks.",
      what_will_happen: ["Check Admin API", "Check Data API"],
      what_will_not_change: ["GSC unchanged"],
      counts: { property_id: "auto-discover", checks: 4 },
      estimated_api_calls: 2,
      estimated_cost_usd: 0.0,
      estimated_seconds: 2,
      publishes_externally: false,
      reversible: true,
      reversibility_note: "Diagnostic probe is read-only.",
      warnings: [],
    });
    vi.mocked(integrationsApi.testGa4).mockResolvedValue({
      status: "failed",
      client_id: "c1",
      property_id: "properties/987654321",
      auth_mode: "service_account",
      service_account_email: "sa@northwind.iam.gserviceaccount.com",
      accessible_properties_count: 1,
      checks: [
        { key: "credentials", label: "Google credentials & token", status: "passed", detail: "Token ready" },
        { key: "id_format", label: "Numeric GA4 Property ID format", status: "passed", detail: "Valid numeric ID" },
        { key: "admin_api", label: "GA4 Admin API & property discovery", status: "passed", detail: "1 property visible" },
        { key: "data_api", label: "GA4 Data API (:runReport) & Viewer permission", status: "failed", detail: "403 permission denied" },
      ],
      diagnosis: {
        code: "permission_denied",
        title: "GA4 property permission denied",
        reason: "Google returned 403 Permission Denied for properties/987654321.",
        fix_steps: ["Open GA4 Admin -> Property Access Management -> add Viewer."],
        service_account_email: "sa@northwind.iam.gserviceaccount.com",
      },
      api_calls_made: 2,
      receipt: {
        action: "integrations.test_ga4",
        status: "failed",
        property_id: "properties/987654321",
        passed_checks: ["credentials", "id_format", "admin_api"],
        failed_checks: ["data_api"],
        diagnosis_code: "permission_denied",
        api_calls_made: 2,
        timestamp: "2026-12-13T00:00:00Z",
      },
    });

    render(<GoogleConnectPanel clientId="c1" isDemo={false} />);

    expect(await screen.findByText("Not connected (optional)")).toBeInTheDocument();
    expect(screen.getAllByText(/AI referral sessions/i).length).toBeGreaterThan(0);

    const testBtn = screen.getByText("Test GA4 Access").closest("button");
    expect(testBtn).not.toBeNull();
    fireEvent.click(testBtn!);
    await waitFor(() => expect(integrationsApi.previewTestGa4).toHaveBeenCalled());
    const confirmBtn = await screen.findByRole("button", { name: /Confirm/i });
    fireEvent.click(confirmBtn);

    expect(await screen.findByText(/GA4 Diagnosis: GA4 property permission denied/i)).toBeInTheDocument();
    expect(await screen.findByText(/GA4 Test Failed: GA4 property permission denied/i)).toBeInTheDocument();
  });
});
