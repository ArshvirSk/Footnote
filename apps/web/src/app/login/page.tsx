"use client";

import { Suspense, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { ArrowLeft, ArrowRight, Lock, LogIn, ShieldCheck } from "lucide-react";
import { devLogin, getToken, me } from "../../lib/api";

function safeRedirectTarget(rawNext: string | null, role: string | null): string {
  if (rawNext && rawNext.startsWith("/") && !rawNext.startsWith("//") && !rawNext.startsWith("/login")) {
    if (role === "client_viewer" && rawNext.startsWith("/ops")) {
      return "/portal";
    }
    return rawNext;
  }
  return role === "client_viewer" ? "/portal" : "/ops";
}

function LoginForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const nextParam = searchParams.get("next");

  const [email, setEmail] = useState("operator@footnote.dev");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!getToken()) return;
    me()
      .then((user) => {
        router.replace(safeRedirectTarget(nextParam, user.role));
      })
      .catch(() => {
        // Invalid or expired token; let the user sign in fresh.
      });
  }, [nextParam, router]);

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await devLogin(email.trim());
      const user = await me();
      router.push(safeRedirectTarget(nextParam, user.role));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Login failed");
      setBusy(false);
    }
  }

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 flex flex-col justify-between p-6 relative overflow-hidden">
      <div className="absolute inset-0 bg-[radial-gradient(ellipse_70%_50%_at_50%_0%,rgba(56,189,248,0.18),rgba(15,23,42,0))]" />

      <div className="max-w-5xl w-full mx-auto relative z-10 flex items-center justify-between">
        <Link href="/" className="inline-flex items-center gap-2 text-xs text-slate-400 hover:text-white transition">
          <ArrowLeft className="w-3.5 h-3.5" />
          Back to overview
        </Link>
        <Link href="/methodology" className="text-xs text-slate-400 hover:text-white transition">
          Measurement methodology
        </Link>
      </div>

      <div className="w-full max-w-md mx-auto relative z-10 my-8">
        <div className="bg-white text-slate-900 border border-slate-200 rounded-2xl shadow-2xl p-8 space-y-6">
          <div className="space-y-2">
            <div className="flex items-center gap-2.5">
              <span className="w-9 h-9 rounded-xl bg-slate-950 border border-slate-800 flex items-center justify-center text-sky-400 font-black">
                F
              </span>
              <div>
                <h1 className="text-xl font-bold text-slate-900 tracking-tight">Sign in to Footnote</h1>
                <p className="text-xs text-slate-500">Agency Ops Console &amp; Client Portal</p>
              </div>
            </div>
          </div>

          <div className="flex items-start gap-2 rounded-xl bg-sky-50/70 border border-sky-200/80 px-3.5 py-2.5 text-xs text-slate-700">
            <ShieldCheck className="w-4 h-4 text-sky-600 shrink-0 mt-0.5" />
            <span>
              Local development workspace — enter a seeded user email to obtain an HS256 JWT (disabled when{" "}
              <code className="font-mono">ENVIRONMENT=production</code>).
            </span>
          </div>

          <form onSubmit={onSubmit} className="space-y-4">
            <div>
              <label htmlFor="email" className="block text-sm font-medium text-slate-700 mb-1.5">
                Work email
              </label>
              <input
                id="email"
                type="email"
                required
                autoComplete="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="w-full px-3.5 py-2.5 border border-slate-300 rounded-xl text-sm text-slate-900 bg-white focus:outline-none focus:ring-2 focus:ring-sky-600 focus:border-sky-600 transition"
                placeholder="operator@footnote.dev"
              />
            </div>

            {error && (
              <div className="text-xs text-rose-700 bg-rose-50 border border-rose-200 rounded-xl px-3.5 py-2.5">
                {error}
              </div>
            )}

            <button
              type="submit"
              disabled={busy}
              className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 bg-slate-900 text-white rounded-xl hover:bg-slate-800 transition font-semibold text-sm disabled:opacity-60 shadow-sm"
            >
              <LogIn className="w-4 h-4" />
              {busy ? "Verifying credentials…" : "Continue to workspace"}
              <ArrowRight className="w-4 h-4" />
            </button>
          </form>

          <div className="pt-4 border-t border-slate-100 flex items-center justify-between text-xs text-slate-500">
            <span className="inline-flex items-center gap-1">
              <Lock className="w-3 h-3 text-slate-400" />
              Role-scoped access
            </span>
            <button
              type="button"
              onClick={() => setEmail("operator@footnote.dev")}
              className="font-medium text-sky-700 hover:underline"
            >
              Use operator@footnote.dev
            </button>
          </div>
        </div>
      </div>

      <div className="max-w-5xl w-full mx-auto relative z-10 text-center text-xs text-slate-500">
        Footnote Managed SEO + AEO/GEO Platform
      </div>
    </div>
  );
}

export default function LoginPage() {
  return (
    <Suspense
      fallback={
        <div className="min-h-screen bg-slate-950 flex items-center justify-center text-slate-400 text-sm">
          Loading sign-in…
        </div>
      }
    >
      <LoginForm />
    </Suspense>
  );
}
