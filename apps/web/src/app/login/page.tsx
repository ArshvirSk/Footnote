"use client";

import { Suspense, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { ArrowLeft, ArrowRight, CheckCircle2, KeyRound, Lock, LogIn, Mail, ShieldCheck, UserPlus } from "lucide-react";
import { authApi, devLogin, me } from "../../lib/api";

function safeRedirectTarget(rawNext: string | null, role: string | null): string {
  if (rawNext && rawNext.startsWith("/") && !rawNext.startsWith("//") && !rawNext.startsWith("/login")) {
    if ((role === "client_viewer" || role === "client_approver") && rawNext.startsWith("/ops")) {
      return "/portal";
    }
    return rawNext;
  }
  return role === "client_viewer" || role === "client_approver" ? "/portal" : "/ops";
}

function LoginForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const nextParam = searchParams.get("next");

  const [mode, setMode] = useState<"signin" | "signup">("signin");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [orgName, setOrgName] = useState("");
  const [devEmail, setDevEmail] = useState("operator@footnote.dev");
  const [devLoginEnabled, setDevLoginEnabled] = useState(false);

  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const [devActionUrl, setDevActionUrl] = useState<string | null>(null);
  const [needsVerify, setNeedsVerify] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    me()
      .then((user) => {
        router.replace(safeRedirectTarget(nextParam, user.role));
      })
      .catch(() => {
        // Signed out; stay on /login.
      });

    authApi
      .config()
      .then((cfg) => setDevLoginEnabled(Boolean(cfg.dev_login_enabled)))
      .catch(() => setDevLoginEnabled(false));
  }, [nextParam, router]);

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setInfo(null);
    setDevActionUrl(null);
    setNeedsVerify(false);

    try {
      if (mode === "signin") {
        const user = await authApi.login(email.trim(), password);
        router.push(safeRedirectTarget(nextParam, user.role));
      } else {
        const res = await authApi.signup({
          email: email.trim(),
          password,
          full_name: fullName.trim() || undefined,
          org_name: orgName.trim() || undefined,
        });
        if (res.status === "signed_in") {
          const user = await me();
          router.push(safeRedirectTarget(nextParam, user.role));
        } else {
          setInfo(res.message);
          setDevActionUrl(res.dev_action_url || null);
          setMode("signin");
          setPassword("");
        }
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Authentication failed";
      setError(msg);
      if (msg.toLowerCase().includes("not verified")) {
        setNeedsVerify(true);
      }
      setBusy(false);
    }
  }

  async function onResendVerify() {
    if (!email.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const res = await authApi.resendVerification(email.trim());
      setInfo(res.message);
      setDevActionUrl(res.dev_action_url || null);
      setNeedsVerify(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not resend verification email");
    } finally {
      setBusy(false);
    }
  }

  async function onDevSubmit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await devLogin(devEmail.trim());
      const user = await me();
      router.push(safeRedirectTarget(nextParam, user.role));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Dev login failed");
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

      <div className="w-full max-w-md mx-auto relative z-10 my-8 space-y-4">
        <div className="bg-white text-slate-900 border border-slate-200 rounded-2xl shadow-2xl p-8 space-y-5">
          <div className="flex items-center gap-2.5">
            <span className="w-9 h-9 rounded-xl bg-slate-950 border border-slate-800 flex items-center justify-center text-sky-400 font-black">
              F
            </span>
            <div>
              <h1 className="text-xl font-bold text-slate-900 tracking-tight">
                {mode === "signin" ? "Sign in to Footnote" : "Create your Footnote workspace"}
              </h1>
              <p className="text-xs text-slate-500">Agency Ops Console &amp; Client Portal</p>
            </div>
          </div>

          <div className="grid grid-cols-2 rounded-xl bg-slate-100 p-1 text-xs font-semibold">
            <button
              type="button"
              onClick={() => {
                setMode("signin");
                setError(null);
              }}
              className={`py-2 rounded-lg transition ${
                mode === "signin" ? "bg-white text-slate-900 shadow-2xs" : "text-slate-500 hover:text-slate-800"
              }`}
            >
              Sign in
            </button>
            <button
              type="button"
              onClick={() => {
                setMode("signup");
                setError(null);
              }}
              className={`py-2 rounded-lg transition ${
                mode === "signup" ? "bg-white text-slate-900 shadow-2xs" : "text-slate-500 hover:text-slate-800"
              }`}
            >
              Create account
            </button>
          </div>

          {info && (
            <div className="text-xs text-emerald-900 bg-emerald-50 border border-emerald-200 rounded-xl px-3.5 py-2.5 space-y-1.5">
              <div className="flex items-start gap-2">
                <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0 mt-0.5" />
                <span>{info}</span>
              </div>
              {devActionUrl && (
                <div className="pt-1 border-t border-emerald-200/80">
                  <Link href={devActionUrl} className="font-semibold text-sky-700 underline break-all">
                    Open local verification link &rarr;
                  </Link>
                </div>
              )}
            </div>
          )}

          <form onSubmit={onSubmit} className="space-y-3.5">
            {mode === "signup" && (
              <>
                <div>
                  <label htmlFor="full-name" className="block text-xs font-semibold text-slate-700 mb-1">
                    Full name
                  </label>
                  <input
                    id="full-name"
                    type="text"
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    placeholder="Alex Rivera"
                    className="w-full px-3.5 py-2.5 border border-slate-300 rounded-xl text-sm text-slate-900 bg-white focus:outline-none focus:ring-2 focus:ring-sky-600"
                  />
                </div>
                <div>
                  <label htmlFor="org-name" className="block text-xs font-semibold text-slate-700 mb-1">
                    Organization / Agency name
                  </label>
                  <input
                    id="org-name"
                    type="text"
                    value={orgName}
                    onChange={(e) => setOrgName(e.target.value)}
                    placeholder="Northwind Digital"
                    className="w-full px-3.5 py-2.5 border border-slate-300 rounded-xl text-sm text-slate-900 bg-white focus:outline-none focus:ring-2 focus:ring-sky-600"
                  />
                </div>
              </>
            )}

            <div>
              <label htmlFor="auth-email" className="block text-xs font-semibold text-slate-700 mb-1">
                Work email
              </label>
              <input
                id="auth-email"
                type="email"
                required
                autoComplete="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="w-full px-3.5 py-2.5 border border-slate-300 rounded-xl text-sm text-slate-900 bg-white focus:outline-none focus:ring-2 focus:ring-sky-600"
                placeholder="you@company.com"
              />
            </div>

            <div>
              <div className="flex items-center justify-between mb-1">
                <label htmlFor="auth-password" className="block text-xs font-semibold text-slate-700">
                  Password
                </label>
                {mode === "signin" && (
                  <Link href="/forgot-password" className="text-xs text-sky-700 hover:underline font-medium">
                    Forgot password?
                  </Link>
                )}
              </div>
              <input
                id="auth-password"
                type="password"
                required
                minLength={8}
                autoComplete={mode === "signin" ? "current-password" : "new-password"}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="w-full px-3.5 py-2.5 border border-slate-300 rounded-xl text-sm text-slate-900 bg-white focus:outline-none focus:ring-2 focus:ring-sky-600"
                placeholder="Minimum 8 characters"
              />
            </div>

            {error && (
              <div className="text-xs text-rose-700 bg-rose-50 border border-rose-200 rounded-xl px-3.5 py-2.5 space-y-1.5">
                <div>{error}</div>
                {needsVerify && (
                  <button
                    type="button"
                    onClick={onResendVerify}
                    className="inline-flex items-center gap-1 font-semibold text-sky-800 underline"
                  >
                    <Mail className="w-3.5 h-3.5" />
                    Resend verification email
                  </button>
                )}
              </div>
            )}

            <button
              type="submit"
              disabled={busy}
              className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 bg-slate-900 text-white rounded-xl hover:bg-slate-800 transition font-semibold text-sm disabled:opacity-60 shadow-sm"
            >
              {mode === "signin" ? <LogIn className="w-4 h-4" /> : <UserPlus className="w-4 h-4" />}
              {busy ? "Please wait…" : mode === "signin" ? "Sign in" : "Create account"}
              <ArrowRight className="w-4 h-4" />
            </button>
          </form>

          <div className="pt-3 border-t border-slate-100 flex items-center justify-between text-xs text-slate-500">
            <span className="inline-flex items-center gap-1">
              <Lock className="w-3 h-3 text-slate-400" />
              httpOnly cookies + CSRF protected
            </span>
            <span className="inline-flex items-center gap-1">
              <KeyRound className="w-3 h-3 text-slate-400" />
              Role-scoped RBAC
            </span>
          </div>
        </div>

        {devLoginEnabled && (
          <div className="bg-slate-900/90 border border-slate-800 rounded-2xl p-5 space-y-3 text-xs text-slate-300">
            <div className="flex items-start gap-2 text-slate-200">
              <ShieldCheck className="w-4 h-4 text-sky-400 shrink-0 mt-0.5" />
              <span>
                Local dev quick sign-in (disabled when <code className="font-mono">ENVIRONMENT=production</code>).
              </span>
            </div>
            <form onSubmit={onDevSubmit} className="flex flex-col sm:flex-row gap-2">
              <input
                aria-label="Dev seeded user email"
                type="email"
                value={devEmail}
                onChange={(e) => setDevEmail(e.target.value)}
                className="flex-1 px-3 py-2 rounded-xl bg-slate-950 border border-slate-700 text-slate-100 text-xs focus:outline-none focus:ring-2 focus:ring-sky-500"
              />
              <button
                type="submit"
                disabled={busy}
                className="px-3.5 py-2 rounded-xl bg-sky-600 hover:bg-sky-500 text-white font-semibold whitespace-nowrap disabled:opacity-60"
              >
                Continue to workspace
              </button>
            </form>
            <div className="flex items-center justify-between text-[11px] text-slate-400">
              <button
                type="button"
                onClick={() => setDevEmail("operator@footnote.dev")}
                className="text-sky-400 hover:underline font-medium"
              >
                Use operator@footnote.dev
              </button>
              <button
                type="button"
                onClick={() => setDevEmail("client@example.com")}
                className="text-slate-300 hover:underline font-medium"
              >
                Use client@example.com
              </button>
            </div>
          </div>
        )}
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
