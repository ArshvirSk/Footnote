/**
 * Footnote Feeds Edge Worker (Cloudflare Workers)
 * - Validates API key from KV
 * - Detects AI crawler User-Agents and emits async bot-hit telemetry
 * - Serves /llms.txt and proxies /search to the Footnote backend
 */

export interface Env {
  API_KEYS: KVNamespace;
  BACKEND_URL: string;
  SERVICE_TOKEN: string;
}

const AI_BOT_PATTERNS: Array<[string, RegExp]> = [
  ["GPTBot", /GPTBot/i],
  ["OAI-SearchBot", /OAI-SearchBot/i],
  ["ChatGPT-User", /ChatGPT-User/i],
  ["ClaudeBot", /ClaudeBot|anthropic-ai/i],
  ["PerplexityBot", /PerplexityBot/i],
  ["Google-Extended", /Google-Extended/i],
  ["CCBot", /CCBot/i],
  ["Bytespider", /Bytespider/i],
  ["Applebot-Extended", /Applebot-Extended/i],
  ["Amazonbot", /Amazonbot/i],
];

function detectAiBot(userAgent: string | null): string | null {
  if (!userAgent) return null;
  for (const [name, pattern] of AI_BOT_PATTERNS) {
    if (pattern.test(userAgent)) return name;
  }
  return null;
}

function emitBotHit(
  env: Env,
  ctx: ExecutionContext,
  clientId: string,
  botName: string,
  path: string,
  userAgent: string,
  statusCode: number,
  cacheHit: boolean,
): void {
  const hitUrl = new URL(`/api/v1/clients/${clientId}/edge/bot-hit`, env.BACKEND_URL);
  ctx.waitUntil(
    fetch(hitUrl.toString(), {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Internal-Service": env.SERVICE_TOKEN,
      },
      body: JSON.stringify({
        bot_name: botName,
        path,
        user_agent: userAgent,
        status_code: statusCode,
        cache_hit: cacheHit,
      }),
    }).catch(() => {}),
  );
}

export default {
  async fetch(request: Request, env: Env, ctx: ExecutionContext): Promise<Response> {
    const url = new URL(request.url);
    const userAgent = request.headers.get("User-Agent") ?? "";
    const botName = detectAiBot(userAgent);

    if (url.pathname === "/health") {
      return new Response(JSON.stringify({ status: "ok" }), {
        headers: { "Content-Type": "application/json" },
      });
    }

    // Public Hosted Feeds pass-through: /feeds/<client_id>/<file> -> API origin
    if (url.pathname.startsWith("/feeds/") && (request.method === "GET" || request.method === "HEAD")) {
      const originUrl = new URL(url.pathname + url.search, env.BACKEND_URL);
      const proxyHeaders = new Headers(request.headers);
      proxyHeaders.set("X-Forwarded-Host", url.host);
      proxyHeaders.set("X-Forwarded-Proto", url.protocol.replace(":", ""));
      proxyHeaders.set("X-Footnote-Proxy", "cloudflare-worker");

      const originResp = await fetch(originUrl.toString(), {
        method: request.method,
        headers: proxyHeaders,
      });
      const cidMatch = /^\/feeds\/([0-9a-f-]{36})\//i.exec(url.pathname);
      if (botName && cidMatch) {
        emitBotHit(env, ctx, cidMatch[1], botName, url.pathname, userAgent, originResp.status, false);
      }
      const outHeaders = new Headers(originResp.headers);
      outHeaders.set("X-Footnote-Proxy", "cloudflare-worker");
      return new Response(request.method === "HEAD" ? null : originResp.body, {
        status: originResp.status,
        statusText: originResp.statusText,
        headers: outHeaders,
      });
    }

    const authHeader = request.headers.get("Authorization");
    if (!authHeader || !authHeader.startsWith("Bearer ")) {
      return new Response("Unauthorized", { status: 401 });
    }
    const token = authHeader.split(" ")[1];
    const clientId = await env.API_KEYS.get(token);
    if (!clientId) {
      return new Response("Forbidden: Invalid API Key", { status: 403 });
    }

    if (url.pathname === "/search" && request.method === "GET") {
      const query = url.searchParams.get("q");
      if (!query) {
        return new Response("Missing query parameter 'q'", { status: 400 });
      }
      const backendUrl = new URL(`/api/v1/clients/${clientId}/edge/search`, env.BACKEND_URL);
      backendUrl.searchParams.set("q", query);

      try {
        const backendResponse = await fetch(backendUrl.toString(), {
          method: "GET",
          headers: { "X-Internal-Service": env.SERVICE_TOKEN },
        });
        const data = await backendResponse.json();
        if (botName) {
          emitBotHit(env, ctx, clientId, botName, url.pathname, userAgent, backendResponse.status, false);
        }
        return new Response(JSON.stringify(data), {
          headers: {
            "Content-Type": "application/json",
            "Cache-Control": "public, max-age=60",
          },
        });
      } catch {
        return new Response(JSON.stringify({ error: "Internal Server Error" }), {
          status: 500,
          headers: { "Content-Type": "application/json" },
        });
      }
    }

    if (botName) {
      emitBotHit(env, ctx, clientId, botName, url.pathname, userAgent, 404, false);
    }
    return new Response("Not Found", { status: 404 });
  },
};
