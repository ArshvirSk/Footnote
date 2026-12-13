"use client";

import { Suspense, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { CheckCircle2, KeyRound } from "lucide-react";
import { BrandWordmark } from "@/components/BrandMark";
import { authApi } from "../../lib/api";

function ResetPasswordInner() {
  const params = useSearchParams();
  const token = params.get("token") || "";
  const [newPassword, setNewPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [busy, setBusy] = useState(false);
  const [doneMsg, setDoneMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!token) {
      setError("Reset token is missing from the URL.");
      return;
    }
    if (newPassword !== confirm) {
      setError("Passwords do not match.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const res = await authApi.resetPassword(token, newPassword);
      setDoneMsg(res.message);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Reset failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="min-h-screen bg-slate-950 flex items-center justify-center p-6">
      <div className="bg-white border border-slate-200 rounded-2xl max-w-md w-full p-8 space-y-5 shadow-2xl">
        <div className="border-b border-slate-100 pb-4">
          <BrandWordmark className="h-8 w-auto" />
        </div>
        <div>
          <h1 className="text-xl font-bold text-slate-900">Choose a new password</h1>
          <p className="text-xs text-slate-500 mt-1">
            Updating your password automatically signs out any older sessions.
          </p>
        </div>

        {doneMsg ? (
          <div className="space-y-4">
            <div className="flex items-start gap-2 text-xs text-emerald-900 bg-emerald-50 border border-emerald-200 rounded-xl px-3.5 py-2.5">
              <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0 mt-0.5" />
              <span>{doneMsg}</span>
            </div>
            <Link
              href="/login"
              className="block text-center w-full px-4 py-2.5 bg-slate-900 text-white rounded-xl text-sm font-semibold hover:bg-slate-800"
            >
              Sign in with new password
            </Link>
          </div>
        ) : (
          <form onSubmit={onSubmit} className="space-y-4">
            <div>
              <label htmlFor="new-pw" className="block text-xs font-semibold text-slate-700 mb-1">
                New password
              </label>
              <input
                id="new-pw"
                type="password"
                required
                minLength={8}
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                placeholder="Minimum 8 characters"
                className="w-full px-3.5 py-2.5 border border-slate-300 rounded-xl text-sm text-slate-900"
              />
            </div>
            <div>
              <label htmlFor="confirm-pw" className="block text-xs font-semibold text-slate-700 mb-1">
                Confirm password
              </label>
              <input
                id="confirm-pw"
                type="password"
                required
                minLength={8}
                value={confirm}
                onChange={(e) => setConfirm(e.target.value)}
                className="w-full px-3.5 py-2.5 border border-slate-300 rounded-xl text-sm text-slate-900"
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
              className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 bg-slate-900 text-white rounded-xl text-sm font-semibold hover:bg-slate-800 disabled:opacity-60"
            >
              <KeyRound className="w-4 h-4" />
              {busy ? "Updating…" : "Update password"}
            </button>
          </form>
        )}
      </div>
    </div>
  );
}

export default function ResetPasswordPage() {
  return (
    <Suspense fallback={<div className="min-h-screen bg-slate-950" />}>
      <ResetPasswordInner />
    </Suspense>
  );
}
