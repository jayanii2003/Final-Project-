"use client";

import React from "react";
import { usePathname } from "next/navigation";
import { BookOpen, Clock, LayoutDashboard, Sparkles } from "lucide-react";

import { PortalShell } from "@/components/PortalShell";
import { AuthProvider } from "@/lib/auth-context";

const NAV = [
  {
    href: "/student/dashboard",
    label: "Dashboard",
    icon: <LayoutDashboard size={20} />,
  },
  { href: "/student/modules", label: "My Modules", icon: <BookOpen size={20} /> },
  {
    href: "/student/lessons",
    label: "Micro-lessons",
    icon: <Sparkles size={20} />,
  },
  { href: "/student/history", label: "Exam History", icon: <Clock size={20} /> },
];

/** Routes under /student that must render without the authenticated shell. */
const PUBLIC_ROUTES = ["/student/login", "/student/register"];

/** The exam runner owns the full viewport and draws its own header. */
const isExamRunner = (pathname: string) =>
  /^\/student\/exam\/[^/]+$/.test(pathname);

export default function StudentLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  const pathname = usePathname();

  // Wrapping the login page in a guard that redirects to the login page is an
  // infinite loop — auth routes must stay outside the provider.
  if (PUBLIC_ROUTES.includes(pathname)) {
    return <>{children}</>;
  }

  // The runner still needs the session (it posts answers as the signed-in
  // student) but not the sidebar chrome.
  if (isExamRunner(pathname)) {
    return <AuthProvider requireRole="Student">{children}</AuthProvider>;
  }

  return (
    <AuthProvider requireRole="Student">
      <PortalShell title="Student Portal" roleLabel="Student" items={NAV}>
        {children}
      </PortalShell>
    </AuthProvider>
  );
}
