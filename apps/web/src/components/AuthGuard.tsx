"use client";

import { useEffect, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import { ShieldCheck } from "lucide-react";
import { clearToken, getToken, me, type Me } from "../lib/api";

interface AuthGuardProps {
  children: React.ReactNode;
  allowedRoles?: string[];
}

/**
 * Client-side session and role gate for authenticated workspaces (/ops, /portal).
 * Prevents protected UI chrome or parallel API fetches from mounting when signed out
 * or when a client_viewer attempts to open the agency ops console.
 */
export default function AuthGuard({ children, allowedRoles }: AuthGuardProps) {
  const router = useRouter();
  const pathname = usePathname();
  const [authorizedUser, setAuthorizedUser] = useState<Me | null>(null);

  useEffect(() => {
    let active = true;
    let unloading = false;
    const handleBeforeUnload = () => {
      unloading = true;
    };
    window.addEventListener("beforeunload", handleBeforeUnload);

    async function verify() {
      const token = getToken();
      if (!token) {
        const next = pathname && pathname.startsWith("/") ? `?next=${encodeURIComponent(pathname)}` : "";
        router.replace(`/login${next}`);
        return;
      }

      try {
        const user = await me();
        if (!active || unloading) return;

        if (allowedRoles && (!user.role || !allowedRoles.includes(user.role))) {
          if (user.role === "client_viewer") {
            router.replace("/portal");
          } else {
            clearToken();
            router.replace("/login");
          }
          return;
        }
        setAuthorizedUser(user);
      } catch {
        if (!active || unloading) return;
        clearToken();
        const next = pathname && pathname.startsWith("/") ? `?next=${encodeURIComponent(pathname)}` : "";
        router.replace(`/login${next}`);
      }
    }

    void verify();
    return () => {
      active = false;
      window.removeEventListener("beforeunload", handleBeforeUnload);
    };
  }, [allowedRoles, pathname, router]);

  if (!authorizedUser) {
    return (
      <div className="min-h-screen bg-slate-50 flex flex-col items-center justify-center p-6 text-slate-500">
        <div className="flex items-center gap-2.5 bg-white border border-slate-200 rounded-xl px-5 py-3.5 shadow-sm">
          <ShieldCheck className="w-4 h-4 text-indigo-600 animate-pulse" />
          <span className="text-sm font-medium text-slate-700">Verifying workspace session…</span>
        </div>
      </div>
    );
  }

  return <>{children}</>;
}
