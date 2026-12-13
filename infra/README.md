# Footnote Hosted Edge Feeds — Production Proxy & DNS Fallback Guide

Footnote publishes grounded HTML pages, `<link rel="canonical">` tags, JSON-LD `Article` schema, `sitemap.xml`, and `llms.txt` to the API origin route `/feeds/{client_id}/{slug}.html`. In production, client traffic should never hit the raw API port directly — place either Cloudflare or Nginx in front of the origin so published URLs live on the client's domain.

## Option 1: Subdirectory Reverse Proxy (`/feeds/*` — Recommended for AEO Equity)

### A. Cloudflare Worker Route (`*clientdomain.com/feeds/*`)
1. Deploy [`apps/feeds-edge/src/index.ts`](../apps/feeds-edge/src/index.ts) (or [`infra/cloudflare/feeds-proxy-worker.ts`](cloudflare/feeds-proxy-worker.ts)) with `BACKEND_URL` / `BACKEND_ORIGIN` pointing to your Footnote API origin (`https://api.footnote.dev`).
2. In the client's Cloudflare DNS zone, attach a **Worker Route** for `https://clientdomain.com/feeds/*` (and `www.clientdomain.com/feeds/*`).
3. Requests to `https://clientdomain.com/feeds/{client_id}/{slug}.html` proxy transparently to the Footnote API origin while preserving `X-Forwarded-Host` and logging AI crawler visits (`GPTBot`, `ClaudeBot`, `PerplexityBot`).

### B. Nginx Reverse Proxy (`infra/nginx/feeds-proxy.conf`)
Include the `location ^~ /feeds/` block from [`infra/nginx/feeds-proxy.conf`](nginx/feeds-proxy.conf) in the client's primary Nginx server block, or boot the bundled Docker Compose Nginx proxy:

```bash
docker compose --profile feeds-proxy up -d
# Verify proxied output:
curl -fsSI http://localhost:8082/feeds/<client_id>/index.html
```

## Option 2: DNS/CNAME Fallback (`feeds.clientdomain.com`)

If a client cannot proxy `/feeds/*` on their apex web server or CDN:
1. Create a DNS record on the client domain:
   ```text
   feeds.clientdomain.com.  300  IN  CNAME  edge.footnote.dev.
   ```
2. Set `custom_domain` on the **Static Edge Feeds** publishing target to `https://feeds.clientdomain.com` (with `mount_path = ""` / mapped via `CLIENT_ID_BY_HOST` in the Worker or `X-Footnote-Client-Id` in Nginx).
3. Canonical links rendered in the HTML & JSON-LD will automatically emit the custom subdomain URL, and post-publish verification checks HTTP `200`, canonical match, and valid JSON-LD against that proxied URL.
