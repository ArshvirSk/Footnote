import { describe, expect, it } from "vitest";
import { scrubSentryBrowserEvent } from "@/lib/sentry";

describe("Milestone 5 Frontend Sentry PII Scrubbing", () => {
  it("strips user PII, emails, Bearer tokens, cookies, and API keys from Sentry events", () => {
    const rawEvent = {
      type: undefined,
      message: "Request failed for operator@example.com with Bearer secret_jwt_token_12345",
      user: {
        id: "user-123",
        email: "operator@example.com",
        username: "operator",
        ip_address: "203.0.113.42",
      },
      request: {
        headers: {
          Authorization: "Bearer super_secret_token",
          Cookie: "footnote_access=abc",
        },
      },
      extra: {
        openaiKey: "sk-proj-abcdefghijklmnopqrstuvwxyz123456",
        contactEmail: "client@example.com",
      },
      breadcrumbs: [
        {
          message: "Called API with AIzaSyDummyGoogleKeyValue1234567890",
          data: { token: "refresh_123" },
        },
      ],
    };

    const scrubbed = scrubSentryBrowserEvent(rawEvent as Parameters<typeof scrubSentryBrowserEvent>[0]);
    expect(scrubbed.user?.id).toBe("user-123");
    expect(scrubbed.user?.email).toBe("[REDACTED]");
    expect(scrubbed.user?.ip_address).toBe("[REDACTED]");
    expect(scrubbed.message).not.toContain("operator@example.com");
    expect(scrubbed.message).not.toContain("secret_jwt_token_12345");
    expect(JSON.stringify(scrubbed)).not.toContain("super_secret_token");
    expect(JSON.stringify(scrubbed)).not.toContain("footnote_access=abc");
    expect(JSON.stringify(scrubbed)).not.toContain("sk-proj-abcdefghijklmnopqrstuvwxyz123456");
    expect(JSON.stringify(scrubbed)).not.toContain("AIzaSyDummyGoogleKeyValue1234567890");
    expect(JSON.stringify(scrubbed)).not.toContain("client@example.com");
  });
});
