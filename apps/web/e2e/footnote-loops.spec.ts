import { expect, test, type APIRequestContext } from "@playwright/test";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import http from "node:http";
import path from "node:path";

const API_BASE = (process.env.PLAYWRIGHT_API_URL || "http://127.0.0.1:8000/api/v1").replace(/\/$/, "");
const API_ORIGIN = new URL(API_BASE).origin;
const TEST_EMAIL = process.env.FOOTNOTE_SMOKE_EMAIL || "operator@footnote.dev";

function findPython(): string {
  const repoRoot = path.resolve(__dirname, "../../..");
  const winVenv = path.join(repoRoot, ".venv", "Scripts", "python.exe");
  const unixVenv = path.join(repoRoot, ".venv", "bin", "python");
  if (fs.existsSync(winVenv)) return winVenv;
  if (fs.existsSync(unixVenv)) return unixVenv;
  return process.platform === "win32" ? "python" : "python3";
}

function runDbHelper(mode: "insert_gap" | "gap_status" | "delete_client", payload: Record<string, string>): string {
  const repoRoot = path.resolve(__dirname, "../../..");
  const script = `
import asyncio, json, os, sys
import asyncpg
from dotenv import load_dotenv
load_dotenv(os.path.join(${JSON.stringify(repoRoot)}, ".env"))
url = (os.getenv("DATABASE_URL_UNPOOLED") or os.getenv("DATABASE_URL_SYNC") or os.getenv("DATABASE_URL") or "").replace("postgresql+asyncpg://", "postgresql://")
mode = sys.argv[1]
data = json.loads(sys.argv[2])
async def main():
    conn = await asyncpg.connect(url)
    try:
        if mode == "insert_gap":
            gid = await conn.fetchval(
                "INSERT INTO gaps (client_id, prompt_id, gap_type, details, status) VALUES ($1, $2, 'absent', $3::jsonb, 'open') RETURNING id::text",
                data["client_id"], data["prompt_id"], json.dumps({"engine": "chatgpt", "prompt_text": data["prompt_text"], "competitors": ["RivalCo"], "brand_mentions": 0, "brand_citations": 0})
            )
            print(gid)
        elif mode == "gap_status":
            st = await conn.fetchval("SELECT status FROM gaps WHERE id = $1", data["gap_id"])
            print(st or "")
        elif mode == "delete_client":
            await conn.execute("DELETE FROM clients WHERE id = $1", data["client_id"])
            print("ok")
    finally:
        await conn.close()
asyncio.run(main())
`;
  return execFileSync(findPython(), ["-c", script, mode, JSON.stringify(payload)], {
    cwd: repoRoot,
    encoding: "utf8",
  }).trim();
}

async function getToken(request: APIRequestContext): Promise<string> {
  const resp = await request.post(`${API_BASE}/auth/dev-login`, {
    data: { email: TEST_EMAIL },
  });
  expect(resp.ok()).toBeTruthy();
  const body = await resp.json();
  return body.access_token as string;
}

test.describe("Footnote M1-M4 Verified E2E Loops", () => {
  let token = "";
  let clientId = "";
  let promptId = "";
  let gapId = "";
  let contentItemId = "";
  let server: http.Server;
  let sitePort = 0;
  let fixedSite = false;

  test.beforeAll(async ({ request }) => {
    server = http.createServer((req, res) => {
      if (req.url === "/robots.txt") {
        res.writeHead(200, { "Content-Type": "text/plain; charset=utf-8" });
        res.end("User-agent: *\nAllow: /\n");
        return;
      }
      res.writeHead(200, { "Content-Type": "text/html; charset=utf-8" });
      const meta = fixedSite
        ? '<meta name="description" content="Playwright verified E2E description fixed cleanly.">'
        : "";
      res.end(
        `<!doctype html><html lang="en"><head><meta charset="utf-8"><title>PW E2E Sandbox Brand</title>${meta}</head><body><h1>PW E2E Sandbox Brand</h1><p>Grounding verification page for Playwright E2E.</p></body></html>`
      );
    });

    await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", () => resolve()));
    const addr = server.address();
    sitePort = typeof addr === "object" && addr ? addr.port : 0;

    token = await getToken(request);
    const hdrs = { Authorization: `Bearer ${token}` };

    const clientResp = await request.post(`${API_BASE}/clients`, {
      headers: hdrs,
      data: {
        name: `PW E2E ${Date.now()}`,
        primary_domain: `127.0.0.1:${sitePort}`,
      },
    });
    expect(clientResp.status()).toBe(201);
    const clientJson = await clientResp.json();
    expect(clientJson.is_demo).toBe(false);
    clientId = clientJson.id;

    // Seed 1 prompt
    const promptResp = await request.post(`${API_BASE}/clients/${clientId}/prompts`, {
      headers: hdrs,
      data: { text: "Which verification platform checks claims reliably?", engines: ["chatgpt"] },
    });
    expect(promptResp.ok()).toBeTruthy();
    promptId = (await promptResp.json()).id;

    // Run baseline site audit so Loop 2 has a genuine missing_description finding
    const auditResp = await request.post(`${API_BASE}/clients/${clientId}/audits`, {
      headers: hdrs,
      data: { url: `http://127.0.0.1:${sitePort}/` },
    });
    expect(auditResp.status()).toBe(201);

    // Seed 1 open gap for Loop 2 & Loop 3
    gapId = runDbHelper("insert_gap", {
      client_id: clientId,
      prompt_id: promptId,
      prompt_text: "Which verification platform checks claims reliably?",
    });

    // Also seed a second gap without a linked brief so "Create brief for this gap" CTA appears
    runDbHelper("insert_gap", {
      client_id: clientId,
      prompt_id: promptId,
      prompt_text: "Unbriefed open visibility gap for CTA check",
    });

    // Configure Hosted Edge Feeds target for Loop 3
    const targetResp = await request.post(`${API_BASE}/clients/${clientId}/publish-targets`, {
      headers: hdrs,
      data: {
        kind: "feeds",
        name: "PW Hosted Feeds Sandbox",
        is_default: true,
        config: { mount_path: "/feeds", custom_domain: API_ORIGIN },
      },
    });
    expect(targetResp.status()).toBe(201);

    // Create brief + content item + version with 2 unverified claims
    const briefResp = await request.post(`${API_BASE}/clients/${clientId}/content/briefs`, {
      headers: hdrs,
      data: {
        title: "Playwright Verification Guide",
        angle: "Demonstrate claim gate, immediate UI state updates, and live Feeds verification",
        prompt_ids: [promptId],
        gap_ids: [gapId],
        sources: [`http://127.0.0.1:${sitePort}/`],
      },
    });
    expect(briefResp.status()).toBe(201);
    const briefId = (await briefResp.json()).id;

    const itemResp = await request.post(`${API_BASE}/clients/${clientId}/content/items`, {
      headers: hdrs,
      data: {
        brief_id: briefId,
        type: "article",
        title: "Playwright Verification Guide",
        slug: "playwright-verification-guide",
        prompt_ids: [promptId],
      },
    });
    expect(itemResp.status()).toBe(201);
    contentItemId = (await itemResp.json()).id;

    const verResp = await request.post(`${API_BASE}/clients/${clientId}/content/items/${contentItemId}/versions`, {
      headers: hdrs,
      data: {
        title: "Playwright Verification Guide",
        body_md: "# Playwright Verification Guide\n\nVerified compliance facts anchored on first-party evidence.",
        claims: [
          { claim: "Audit crawler checks live canonical tags.", source: `http://127.0.0.1:${sitePort}/` },
          { claim: "Supports deterministic proof-point notes.", source: `http://127.0.0.1:${sitePort}/` },
        ],
      },
    });
    expect(verResp.status()).toBe(201);
  });

  test.afterAll(async () => {
    server?.close();
    if (clientId) {
      runDbHelper("delete_client", { client_id: clientId });
    }
  });

  async function loginAndSelectClient(page: import("@playwright/test").Page) {
    await page.goto("/login");
    await page.getByRole("button", { name: /Use operator@footnote\.dev/i }).click();
    await page.getByRole("button", { name: /Continue to workspace/i }).click();
    await page.waitForURL(/\/ops/);
    await expect(page.getByRole("button", { name: /Open activity history/i })).toBeVisible();
    await page.evaluate((cid) => {
      window.localStorage.setItem("footnote_client_id", cid);
    }, clientId);
  }

  test("Loop 1: Collection preview estimate & server-persisted receipt in ActivityDrawer", async ({ page }) => {
    await loginAndSelectClient(page);
    await page.goto("/ops/visibility");

    const runLiveBtn = page.getByRole("button", { name: /Run Live Collection$/i });
    await expect(runLiveBtn).toBeVisible();
    await runLiveBtn.click();

    // ActionPreview must render cost estimate and live API mode before Confirm
    await expect(page.getByText("Cost (estimate)")).toBeVisible();
    await expect(page.getByText("live API", { exact: true })).toBeVisible();

    await page.getByRole("button", { name: /Confirm & Run/i }).click();
    await expect(page.getByText(/Live Engine Collection Dispatched/i)).toBeVisible();

    // Open "What happened" drawer and confirm persisted server receipt even after reload
    await page.getByRole("button", { name: /Open activity history/i }).click();
    await expect(page.getByText(/collection/i).first()).toBeVisible();

    await page.reload();
    await page.getByRole("button", { name: /Open activity history/i }).click();
    await expect(page.getByText(/collection/i).first()).toBeVisible();
  });

  test("Loop 2: Audit finding dev draft -> verify live fix + guards (ignore reason & simulated gap proof)", async ({
    page,
    request,
  }) => {
    await loginAndSelectClient(page);
    await page.goto("/ops/fix");

    // Verify corrected gap CTA label (never "Fix now" on content gap)
    await expect(page.getByRole("button", { name: /Create brief for this gap$/i }).first()).toBeVisible();

    // Scope to the missing_description finding card (ties on impact with missing_json_ld)
    const descCard = page
      .locator(".rounded-xl")
      .filter({ hasText: "missing description: Page has no meta description" })
      .first();
    const draftBtn = descCard.getByRole("button", { name: /Generate fix for client developer$/i });
    await expect(draftBtn).toBeVisible();
    await draftBtn.click();
    await expect(page.getByText("Cost (estimate)")).toBeVisible();
    await page.getByRole("button", { name: /Confirm & Run/i }).click();
    await expect(descCard.getByRole("button", { name: /Download dev brief/i })).toBeVisible();

    // Negative assertion: Ignore without reason is rejected in UI (disabled Save) & API (422)
    await descCard.getByRole("button", { name: /Mark as ignored/i }).click();
    const saveStatusBtn = page.getByRole("button", { name: /Save status/i });
    await expect(saveStatusBtn).toBeDisabled();
    await page.getByRole("button", { name: /^Cancel$/i }).click();

    const apiIgnoreResp = await request.post(`${API_BASE}/clients/${clientId}/fix/issues/gap:${gapId}/mark`, {
      headers: { Authorization: `Bearer ${token}` },
      data: { status: "ignored", reason: "" },
    });
    expect(apiIgnoreResp.status()).toBe(422);

    // Fix live target HTML and verify ONLY this issue closes cleanly
    fixedSite = true;
    const verifyFindingBtn = descCard.getByRole("button", { name: /Verify this fix$/i });
    await verifyFindingBtn.click();
    await expect(page.getByText("Cost (estimate)")).toBeVisible();
    await page.getByRole("button", { name: /Confirm & Run/i }).click();
    await expect(page.getByText(/Fix Verified/i)).toBeVisible();

    // Negative assertion: Simulated (mock) collection is rejected on real non-demo websites & never closes a gap
    const simResp = await request.post(`${API_BASE}/clients/${clientId}/collection/run`, {
      headers: { Authorization: `Bearer ${token}` },
      data: { engines: ["chatgpt"], k: 2, mock: true },
    });
    expect(simResp.status()).toBe(400);
    const gapVerifyResp = await request.post(`${API_BASE}/clients/${clientId}/fix/issues/gap:${gapId}/verify`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    expect(gapVerifyResp.ok()).toBeTruthy();
    const gapVerifyJson = await gapVerifyResp.json();
    expect(gapVerifyJson.after_status).toBe("open");
    expect(gapVerifyJson.verification_result).not.toBe("verified_fixed");
    expect(runDbHelper("gap_status", { gap_id: gapId })).toBe("open");
  });

  test("Loop 3: Content claims gate, immediate badge updates, approve & live Feeds HTTP 200 publish", async ({
    page,
    request,
  }) => {
    await loginAndSelectClient(page);
    await page.goto(`/ops/content/${contentItemId}`);

    // Unverified claims counter appears on header signoff button
    const gateBtn = page.getByRole("button", { name: /Review Signoff Gate/i });
    await expect(gateBtn).toContainText("2 unverified");

    // Backend signoff endpoint strictly blocks unverified approval with 409
    const itemDetail = await (
      await request.get(`${API_BASE}/clients/${clientId}/content/items/${contentItemId}`, {
        headers: { Authorization: `Bearer ${token}` },
      })
    ).json();
    const approvalId = itemDetail.current_version.approval_id as string;
    const blockedApprove = await request.post(
      `${API_BASE}/clients/${clientId}/content/approvals/${approvalId}/action`,
      {
        headers: { Authorization: `Bearer ${token}` },
        data: { action: "approve", comment: "Blocked test" },
      }
    );
    expect(blockedApprove.status()).toBe(409);

    // UI modal blocks Approve Draft for Publishing while claims are unverified
    await gateBtn.click();
    const approveBtn = page.getByRole("button", { name: /Approve Draft for Publishing$/i });
    await expect(approveBtn).toBeDisabled();
    await page.getByRole("button", { name: /^Cancel$/i }).click();

    // Open Claims tab, verify source URL visible beside Verify/Waive, clear both WITHOUT reload
    await page.getByRole("button", { name: /Claims & Grounding/i }).click();
    await expect(page.locator(`a[href="http://127.0.0.1:${sitePort}/"]`).first()).toBeVisible();

    // Claim 1: Verify -> header badge updates immediately from (2 unverified) to (1 unverified) without reload
    await page.getByRole("button", { name: /Verify Claim/i }).first().click();
    await page
      .getByPlaceholder(/Confirmed in Q3 product benchmark/i)
      .fill("Confirmed directly against local test source URL.");
    await page.getByRole("button", { name: /Persist Claim Verification/i }).click();
    await expect(page.getByRole("button", { name: /Review Signoff Gate/i })).toContainText("1 unverified");

    // Claim 2: Waive -> header badge immediately clears unverified suffix without reload
    await page.getByRole("button", { name: /^Waive \(reason\)$/i }).first().click();
    await page
      .getByPlaceholder(/Subjective editorial framing waived/i)
      .fill("Editorial phrasing waived for Playwright E2E.");
    await page.getByRole("button", { name: /Persist Claim Waiver/i }).click();
    await expect(page.getByRole("button", { name: /^Review Signoff Gate$/i })).toBeVisible();
    await expect(page.getByRole("button", { name: /Review Signoff Gate/i })).not.toContainText("unverified");

    // Approve Draft -> Choose Target & Publish -> Hosted Feeds -> live HTTP 200 verification
    await page.getByRole("button", { name: /Review Signoff Gate/i }).click();
    const enabledApproveBtn = page.getByRole("button", { name: /Approve Draft for Publishing$/i });
    await expect(enabledApproveBtn).toBeEnabled();
    await enabledApproveBtn.click();
    await expect(page.getByText(/Cost \(estimate\)/i)).toBeVisible();
    await page.getByRole("button", { name: /Confirm & Run/i }).click();

    const publishOpenBtn = page.getByRole("button", { name: /Choose Target & Publish/i });
    await expect(publishOpenBtn).toBeVisible();
    await publishOpenBtn.click();

    await page.getByRole("button", { name: /Publish to Target$/i }).click();
    await expect(page.getByText("Cost (estimate)")).toBeVisible();
    await page.getByRole("button", { name: /Confirm & Run/i }).click();

    // Wait for live publication verification to complete (HTTP 200 canonical + JSON-LD)
    await expect(page.getByText(/Live & Schema Verified/i)).toBeVisible({ timeout: 20_000 });
    expect(runDbHelper("gap_status", { gap_id: gapId })).toBe("verified_published");
  });

  test("Loop 4: Cookie/CSRF session, signed single-use client invite, and logout everywhere", async ({
    browser,
    request,
    page,
  }) => {
    // 1. Browser login sets httpOnly footnote_access + footnote_csrf cookies with ZERO JWT in localStorage
    await loginAndSelectClient(page);
    const localToken = await page.evaluate(() => window.localStorage.getItem("footnote_token"));
    expect(localToken).toBeNull();
    const cookies = await page.context().cookies();
    const accessCookie = cookies.find((c) => c.name === "footnote_access");
    const csrfCookie = cookies.find((c) => c.name === "footnote_csrf");
    expect(accessCookie?.httpOnly).toBe(true);
    expect(csrfCookie?.value).toBeTruthy();

    // 2. Operator issues a signed single-use client_approver invitation for the E2E client
    const inviteEmail = `pw_approver_${Date.now()}@example.com`;
    const invResp = await request.post(`${API_BASE}/auth/invitations`, {
      headers: { Authorization: `Bearer ${token}` },
      data: { email: inviteEmail, role: "client_approver", client_ids: [clientId] },
    });
    expect(invResp.status()).toBe(201);
    const invJson = await invResp.json();
    const invitePath = new URL(invJson.invite_url).pathname + new URL(invJson.invite_url).search;

    // 3. Invited user opens signed link in a fresh browser context, accepts invite -> lands in /portal
    const clientCtx = await browser.newContext();
    const clientPage = await clientCtx.newPage();
    await clientPage.goto(invitePath);
    await expect(clientPage.getByText(inviteEmail)).toBeVisible();
    await clientPage.getByLabel(/Your name/i).fill("PW Approver");
    await clientPage.getByLabel(/Set your password/i).fill("Approver-PW-1234!");
    await clientPage.getByRole("button", { name: /Accept invitation & sign in/i }).click();
    await clientPage.waitForURL(/\/portal/);
    await expect(clientPage.getByText(inviteEmail)).toBeVisible();

    // 4. Reload keeps cookie session; visiting /portal/settings -> Log out everywhere revokes session
    await clientPage.reload();
    await expect(clientPage.getByText(inviteEmail)).toBeVisible();
    await clientPage.goto("/portal/settings");
    await clientPage.getByRole("button", { name: /Log out everywhere/i }).click();
    await clientPage.waitForURL(/\/login/);

    // Replaying the same single-use invite link fails clearly
    await clientPage.goto(invitePath);
    await expect(clientPage.getByText(/invalid, already used, revoked, or expired/i)).toBeVisible();
    await clientCtx.close();
  });
});
