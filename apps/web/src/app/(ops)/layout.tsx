import type { Metadata } from "next";
import AuthGuard from "../../components/AuthGuard";
import OpsHeader from "./OpsHeader";
import OpsSidebar from "./OpsSidebar";
import ModelDriftBanner from "./ModelDriftBanner";

export const metadata: Metadata = {
  title: "Footnote Ops Console",
  description: "Internal operations and agency dashboard",
};

const OPS_ROLES = ["owner", "admin", "strategist", "editor", "analyst"];

export default function OpsLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <AuthGuard allowedRoles={OPS_ROLES}>
      <div className="min-h-screen bg-slate-50 flex">
        <OpsSidebar />

        {/* Main content */}
        <main className="flex-1 min-w-0 flex flex-col">
          <OpsHeader />
          <ModelDriftBanner />
          <div className="flex-1 p-5 sm:p-8">
            {children}
          </div>
        </main>
      </div>
    </AuthGuard>
  );
}
