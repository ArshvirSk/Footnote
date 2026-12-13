/**
 * Standalone Cloudflare Worker for routing `clientdomain.com/feeds/*` (or
 * CNAME fallback `feeds.clientdomain.com/*`) to the Footnote API origin.
 *
 * Deploy alongside a Worker Route (`*clientdomain.com/feeds/*`) or Custom Domain CNAME.
 */

export interface FeedsProxyEnv {
  BACKEND_ORIGIN: string; // e.g. https://api.footnote.dev
  CLIENT_ID_BY_HOST?: string; // Optional JSON map: {"feeds.clientdomain.com": "<client_uuid>"}
}

export async function handleFeedsProxyRequest(
  request: Request,
  env: FeedsProxyEnv,
): Promise<Response> {
  const incomingUrl = new URL(request.url);
  if (incomingUrl.pathname === "/healthz") {
    return new Response("ok", { status: 200 });
  }

  if (request.method !== "GET" && request.method !== "HEAD") {
    return new Response("Method Not Allowed", { status: 405, headers: { Allow: "GET, HEAD" } });
  }

  let upstreamPath = incomingUrl.pathname;

  // Subdirectory path: /feeds/<client_id>/<file> -> pass straight through to API origin
  if (!upstreamPath.startsWith("/feeds/")) {
    // DNS/CNAME fallback: rewrite subdomain host (e.g. feeds.client.com/index.html) -> /feeds/<cid>/index.html
    let hostMap: Record<string, string> = {};
    if (env.CLIENT_ID_BY_HOST) {
      try {
        hostMap = JSON.parse(env.CLIENT_ID_BY_HOST) as Record<string, string>;
      } catch {
        return new Response("Invalid CLIENT_ID_BY_HOST configuration", { status: 500 });
      }
    }
    const mappedCid = hostMap[incomingUrl.hostname];
    if (!mappedCid) {
      return new Response("Not Found: configure /feeds/<client_id>/* route or CLIENT_ID_BY_HOST CNAME map", {
        status: 404,
      });
    }
    const suffix = upstreamPath === "/" ? "/index.html" : upstreamPath;
    upstreamPath = `/feeds/${mappedCid}${suffix}`;
  }

  const upstreamUrl = new URL(upstreamPath + incomingUrl.search, env.BACKEND_ORIGIN);
  const headers = new Headers(request.headers);
  headers.delete("host");
  headers.set("X-Forwarded-Host", incomingUrl.host);
  headers.set("X-Forwarded-Proto", incomingUrl.protocol.replace(":", ""));
  headers.set("X-Footnote-Proxy", "cloudflare-worker");

  const upstreamResp = await fetch(upstreamUrl.toString(), {
    method: request.method,
    headers,
  });

  const outHeaders = new Headers(upstreamResp.headers);
  outHeaders.set("X-Footnote-Proxy", "cloudflare-worker");
  if (!outHeaders.has("Cache-Control") && upstreamResp.ok) {
    outHeaders.set("Cache-Control", "public, max-age=300, stale-while-revalidate=60");
  }

  return new Response(request.method === "HEAD" ? null : upstreamResp.body, {
    status: upstreamResp.status,
    statusText: upstreamResp.statusText,
    headers: outHeaders,
  });
}

const worker = {
  async fetch(request: Request, env: FeedsProxyEnv): Promise<Response> {
    return handleFeedsProxyRequest(request, env);
  },
};

export default worker;
