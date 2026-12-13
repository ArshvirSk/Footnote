"use client";

import * as Sentry from "@sentry/browser";

const EMAIL_RE = /\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b/g;
const BEARER_RE = /\bBearer\s+[A-Za-z0-9\-._~+/]+=*/gi;
const API_KEY_RE = /\b(?:sk-(?:proj-|ant-|live-|test-)?[A-Za-z0-9_-]{16,}|AIza[0-9A-Za-z\-_]{20,})\b/g;

function scrubText(value: string): string {
  return value
    .replace(EMAIL_RE, "[REDACTED_EMAIL]")
    .replace(BEARER_RE, "Bearer [REDACTED]")
    .replace(API_KEY_RE, "[REDACTED_API_KEY]");
}

function scrubUnknown(val: unknown): unknown {
  if (typeof val === "string") return scrubText(val);
  if (Array.isArray(val)) return val.map(scrubUnknown);
  if (val && typeof val === "object") {
    const out: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(val as Record<string, unknown>)) {
      const kl = k.toLowerCase();
      if (["email", "password", "token", "secret", "cookie", "authorization", "csrf"].some((w) => kl.includes(w))) {
        out[k] = "[REDACTED]";
      } else {
        out[k] = scrubUnknown(v);
      }
    }
    return out;
  }
  return val;
}

export function scrubSentryBrowserEvent(event: Sentry.ErrorEvent): Sentry.ErrorEvent {
  const cleaned = { ...event };
  if (cleaned.user) {
    cleaned.user = {
      ...cleaned.user,
      email: cleaned.user.email ? "[REDACTED]" : undefined,
      username: cleaned.user.username ? "[REDACTED]" : undefined,
      ip_address: cleaned.user.ip_address ? "[REDACTED]" : undefined,
    };
  }
  if (cleaned.message) {
    cleaned.message = scrubText(cleaned.message);
  }
  if (cleaned.request) {
    cleaned.request = scrubUnknown(cleaned.request) as Sentry.RequestEventData;
  }
  if (cleaned.extra) {
    cleaned.extra = scrubUnknown(cleaned.extra) as Record<string, unknown>;
  }
  if (cleaned.breadcrumbs) {
    cleaned.breadcrumbs = cleaned.breadcrumbs.map((b) => ({
      ...b,
      message: b.message ? scrubText(b.message) : b.message,
      data: b.data ? (scrubUnknown(b.data) as Record<string, unknown>) : b.data,
    }));
  }
  return cleaned;
}

let initialized = false;

export function initBrowserSentry(): boolean {
  if (initialized) return true;
  const dsn = (process.env.NEXT_PUBLIC_SENTRY_DSN || "").trim();
  if (!dsn) return false;
  Sentry.init({
    dsn,
    beforeSend: scrubSentryBrowserEvent,
  });
  initialized = true;
  return true;
}

export function captureBrowserException(error: unknown): void {
  if (!initBrowserSentry()) return;
  Sentry.captureException(error);
}
