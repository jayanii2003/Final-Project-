"use client";

import React from "react";
import { usePathname } from "next/navigation";
import {
  BarChart3,
  BookOpen,
  FileSignature,
  LayoutDashboard,
  User,
  UserCheck,
  Users,
} from "lucide-react";

import { PortalShell } from "@/components/PortalShell";
import { AuthProvider } from "@/lib/auth-context";

const NAV = [
  {
    href: "/admin/dashboard",
    label: "Dashboard",
    icon: <LayoutDashboard size={20} />,
  },
  { href: "/admin/users", label: "User Management", icon: <Users size={20} /> },
  {
    href: "/admin/approvals",
    label: "Lecturer Approval",
    icon: <UserCheck size={20} />,
  },
  { href: "/admin/modules", label: "Modules", icon: <BookOpen size={20} /> },
  {
    href: "/admin/exams",
    label: "Examinations",
    icon: <FileSignature size={20} />,
  },
  { href: "/admin/reports", label: "Reports", icon: <BarChart3 size={20} /> },
  { href: "/admin/profile", label: "Profile", icon: <User size={20} /> },
];

const PUBLIC_ROUTES = ["/admin/login"];

export default function AdminLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  const pathname = usePathname();

  if (PUBLIC_ROUTES.includes(pathname)) {
    return <>{children}</>;
  }

  return (
    <AuthProvider requireRole="Admin">
      <PortalShell title="Admin Portal" roleLabel="Admin" items={NAV}>
        {children}
      </PortalShell>
    </AuthProvider>
  );
}
