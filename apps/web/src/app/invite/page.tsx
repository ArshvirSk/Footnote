"use client";

import { Suspense, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { AlertCircle, Building2, CheckCircle2, Loader2, ShieldCheck } from "lucide-react";
import { authApi, type InvitationPreview } from "../../lib/api";

function AcceptInviteInner() {
  const router = useRouter();
  const params = useSearchParams();
  const token = params.get("token") || "";

  const [preview, setPreview] = useState<InvitationPreview | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);

  useEffect(() => {
    if (!token) return;
    authApi
      .previewInvitation(token)
      .then((data) => setPreview(data))
      .catch((err) => {
        setLoadError(err instanceof Error ? err.message : "Invitation is invalid, used, revoked, or expired.");
      });
  }, [token]);

  const effectiveError = !token ? "Invitation link is missing a token." : loadError;

  async function onAccept(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setSubmitError(null);
    try {
      const user = await authApi.acceptInvitation({
        token,
        password,
        full_name: fullName.trim() || undefined,
      });
      const isPortal = user.role === "client_approver" || user.role === "client_viewer";
      router.push(isPortal ? "/portal" : "/ops");
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : "Could not accept invitation");
      setBusy(false);
    }
  }

  return (
    <div className="min-h-screen bg-slate-950 flex items-center justify-center p-6">
      <div className="bg-white border border-slate-200 rounded-2xl max-w-md w-full p-8 space-y-5 shadow-2xl">
        <div className="flex items-center gap-2.5">
          <span className="w-9 h-9 rounded-xl bg-slate-950 flex items-center justify-center text-sky-400 font-black">
            F
          </span>
          <div>
            <h1 className="text-lg font-bold text-slate-900">Accept Footnote Invitation</h1>
            <p className="text-xs text-slate-500">Single-use expiring workspace invite</p>
          </div>
        </div>

        {!preview && !effectiveError && (
          <div className="py-8 text-center text-xs text-slate-500 space-y-2">
            <Loader2 className="w-6 h-6 animate-spin mx-auto text-sky-600" />
            <div>Validating invitation link…</div>
          </div>
        )}

        {effectiveError && (
          <div className="space-y-4">
            <div className="flex items-start gap-2 text-xs text-rose-800 bg-rose-50 border border-rose-200 rounded-xl p-3.5">
              <AlertCircle className="w-4 h-4 text-rose-600 shrink-0 mt-0.5" />
              <span>{effectiveError}</span>
            </div>
            <Link
              href="/login"
              className="block text-center w-full px-4 py-2.5 bg-slate-900 text-white rounded-xl text-sm font-semibold hover:bg-slate-800"
            >
              Go to Sign In
            </Link>
          </div>
        )}

        {preview && (
          <form onSubmit={onAccept} className="space-y-4">
            <div className="rounded-xl bg-slate-50 border border-slate-200 p-3.5 text-xs space-y-1.5">
              <div className="flex items-center gap-1.5 font-semibold text-slate-900">
                <Building2 className="w-3.5 h-3.5 text-slate-500" />
                {preview.org_name}
              </div>
              <div className="text-slate-600">
                Email: <span className="font-mono font-semibold text-slate-900">{preview.email}</span>
              </div>
              <div className="text-slate-600">
                Assigned role:{" "}
                <span className="px-2 py-0.5 rounded bg-emerald-100 text-emerald-800 font-bold uppercase text-[10px]">
                  {preview.role.replace("_", " ")}
                </span>
              </div>
              {preview.clients.length > 0 && (
                <div className="text-slate-600">
                  Websites: {preview.clients.map((c) => c.name).join(", ")}
                </div>
              )}
            </div>

            <div>
              <label htmlFor="invite-name" className="block text-xs font-semibold text-slate-700 mb-1">
                Your name
              </label>
              <input
                id="invite-name"
                type="text"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                placeholder="Jordan Lee"
                className="w-full px-3.5 py-2.5 border border-slate-300 rounded-xl text-sm text-slate-900"
              />
            </div>

            <div>
              <label htmlFor="invite-password" className="block text-xs font-semibold text-slate-700 mb-1">
                Set your password
              </label>
              <input
                id="invite-password"
                type="password"
                required
                minLength={8}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Minimum 8 characters"
                className="w-full px-3.5 py-2.5 border border-slate-300 rounded-xl text-sm text-slate-900"
              />
            </div>

            {submitError && (
              <div className="text-xs text-rose-700 bg-rose-50 border border-rose-200 rounded-xl px-3.5 py-2.5">
                {submitError}
              </div>
            )}

            <button
              type="submit"
              disabled={busy}
              className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 bg-slate-900 text-white rounded-xl text-sm font-semibold hover:bg-slate-800 disabled:opacity-60"
            >
              {busy ? <Loader2 className="w-4 h-4 animate-spin" /> : <CheckCircle2 className="w-4 h-4" />}
              {busy ? "Activating account…" : "Accept invitation & sign in"}
            </button>

            <div className="flex items-center justify-center gap-1.5 text-[11px] text-slate-400">
              <ShieldCheck className="w-3.5 h-3.5" />
              Role is enforced server-side upon activation.
            </div>
          </form>
        )}
      </div>
    </div>
  );
}

export default function InvitePage() {
  return (
    <Suspense fallback={<div className="min-h-screen bg-slate-950" />}>
      <AcceptInviteInner />
    </Suspense>
  );
}
