import type { Metadata } from "next";
import AuthGuard from "../../components/AuthGuard";
import PortalHeader from "./PortalHeader";

export const metadata: Metadata = {
  title: "Client Portal | Footnote",
  description: "View your brand visibility and approve content.",
};

const PORTAL_ROLES = ["owner", "admin", "strategist", "editor", "client_approver", "client_viewer"];

export default function PortalLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <AuthGuard allowedRoles={PORTAL_ROLES}>
      <div className="min-h-screen bg-[#FAFAFA] flex flex-col font-sans">
        <PortalHeader />
        <main className="flex-1 w-full p-5 sm:p-8">
          {children}
        </main>
      </div>
    </AuthGuard>
  );
}
