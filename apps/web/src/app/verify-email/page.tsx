"use client";

import { Suspense, useEffect, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { AlertCircle, CheckCircle2, Loader2 } from "lucide-react";
import { BrandWordmark } from "@/components/BrandMark";
import { authApi } from "../../lib/api";

function VerifyEmailInner() {
  const params = useSearchParams();
  const token = params.get("token") || "";
  const [status, setStatus] = useState<"loading" | "ok" | "error">("loading");
  const [message, setMessage] = useState("Verifying your email address…");

  useEffect(() => {
    if (!token) return;
    authApi
      .verifyEmail(token)
      .then((res) => {
        setStatus("ok");
        setMessage(res.message);
      })
      .catch((err) => {
        setStatus("error");
        setMessage(err instanceof Error ? err.message : "Verification link is invalid or expired.");
      });
  }, [token]);

  const effectiveStatus = !token ? "error" : status;
  const effectiveMessage = !token ? "Missing verification token." : message;

  return (
    <div className="min-h-screen bg-slate-950 flex items-center justify-center p-6">
      <div className="bg-white border border-slate-200 rounded-2xl max-w-md w-full p-8 text-center space-y-4 shadow-2xl">
        <div className="flex justify-center border-b border-slate-100 pb-4">
          <BrandWordmark className="h-8 w-auto" />
        </div>
        {effectiveStatus === "loading" && <Loader2 className="w-8 h-8 animate-spin text-sky-600 mx-auto" />}
        {effectiveStatus === "ok" && <CheckCircle2 className="w-10 h-10 text-emerald-600 mx-auto" />}
        {effectiveStatus === "error" && <AlertCircle className="w-10 h-10 text-rose-600 mx-auto" />}
        <h1 className="text-lg font-bold text-slate-900">
          {effectiveStatus === "ok"
            ? "Email verified"
            : effectiveStatus === "error"
            ? "Verification failed"
            : "Verifying email"}
        </h1>
        <p className="text-sm text-slate-600">{effectiveMessage}</p>
        <Link
          href="/login"
          className="inline-flex items-center justify-center px-4 py-2.5 rounded-xl bg-slate-900 text-white text-sm font-semibold hover:bg-slate-800"
        >
          Go to Sign In
        </Link>
      </div>
    </div>
  );
}

export default function VerifyEmailPage() {
  return (
    <Suspense fallback={<div className="min-h-screen bg-slate-950" />}>
      <VerifyEmailInner />
    </Suspense>
  );
}
