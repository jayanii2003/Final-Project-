"use client";

import React from "react";
import { usePathname } from "next/navigation";
import {
  BarChart3,
  BookOpen,
  Database,
  FileSignature,
  LayoutDashboard,
  Users,
} from "lucide-react";

import { PortalShell } from "@/components/PortalShell";
import { AuthProvider } from "@/lib/auth-context";

const NAV = [
  {
    href: "/lecturer/dashboard",
    label: "Dashboard",
    icon: <LayoutDashboard size={20} />,
  },
  { href: "/lecturer/modules", label: "Modules", icon: <BookOpen size={20} /> },
  {
    href: "/lecturer/questions",
    label: "Question Bank",
    icon: <Database size={20} />,
  },
  {
    href: "/lecturer/exams",
    label: "Exams",
    icon: <FileSignature size={20} />,
  },
  { href: "/lecturer/students", label: "Students", icon: <Users size={20} /> },
  { href: "/lecturer/reports", label: "Reports", icon: <BarChart3 size={20} /> },
];

/** Registration lives under /lecturer but must be reachable unauthenticated. */
const PUBLIC_ROUTES = ["/lecturer/register"];

export default function LecturerLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  const pathname = usePathname();

  if (PUBLIC_ROUTES.includes(pathname)) {
    return <>{children}</>;
  }

  return (
    <AuthProvider requireRole="Lecturer">
      <PortalShell title="Instructor Portal" roleLabel="Lecturer" items={NAV}>
        {children}
      </PortalShell>
    </AuthProvider>
  );
}
