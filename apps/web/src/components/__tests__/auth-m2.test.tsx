import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import LoginPage from "../../app/login/page";
import { api, authApi } from "../../lib/api";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

describe("Milestone 2 Cookie + CSRF + Auth UI", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
    document.cookie = "footnote_csrf=; Max-Age=0; path=/";
  });

  it("sends credentials=include and X-CSRF-Token on mutations without storing JWT in localStorage", async () => {
    document.cookie = "footnote_csrf=csrf-abc-123; path=/";
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(
        new Response(JSON.stringify({ status: "ok" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })
      );

    await api.post("/clients", { name: "Test Brand", primary_domain: "example.com" });

    expect(fetchSpy).toHaveBeenCalledTimes(1);
    const [, init] = fetchSpy.mock.calls[0];
    expect(init?.credentials).toBe("include");
    const headers = init?.headers as Headers;
    expect(headers.get("X-CSRF-Token")).toBe("csrf-abc-123");
    expect(window.localStorage.getItem("footnote_token")).toBeNull();
  });

  it("refreshes expired session once via /auth/refresh on 401 before succeeding", async () => {
    document.cookie = "footnote_csrf=csrf-refresh-99; path=/";
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(new Response(JSON.stringify({ detail: "Expired" }), { status: 401 }))
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ user_id: "u1", email: "a@example.com" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ user_id: "u1", email: "a@example.com", role: "owner", client_ids: [] }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })
      );

    const res = await api.get<{ email: string }>("/auth/me");
    expect(res.email).toBe("a@example.com");
    expect(fetchSpy).toHaveBeenCalledTimes(3);
    expect(String(fetchSpy.mock.calls[1][0])).toContain("/api/v1/auth/refresh");
  });

  it("renders real email/password sign-in and hides dev quick login in production", async () => {
    vi.spyOn(authApi, "config").mockResolvedValue({
      dev_login_enabled: false,
      require_verified_email: true,
    });
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ detail: "Unauthorized" }), { status: 401 }));

    render(<LoginPage />);

    expect(await screen.findByLabelText(/Work email/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/Password/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^Create account$/i })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Forgot password\?/i })).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.queryByText(/Local dev quick sign-in/i)).not.toBeInTheDocument();
    });
  });
});
