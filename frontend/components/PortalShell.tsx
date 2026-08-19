"use client";

/**
 * Shared sidebar shell for the three role portals.
 *
 * Replaces three near-identical layouts that each fetched the user themselves
 * and each read `user.name` — a field the API does not return (it is
 * `full_name`), which is why every sidebar silently displayed its hardcoded
 * placeholder instead of the signed-in user.
 */

import React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Bell, LogOut, ShieldCheck, User } from "lucide-react";

import { useAuth } from "@/lib/auth-context";

export interface NavItem {
  href: string;
  label: string;
  icon: React.ReactNode;
}

interface PortalShellProps {
  title: string;
  roleLabel: string;
  items: NavItem[];
  children: React.ReactNode;
}

export function PortalShell({
  title,
  roleLabel,
  items,
  children,
}: PortalShellProps) {
  const pathname = usePathname();
  const { user, loading, signOut } = useAuth();

  const displayName = user?.full_name ?? (loading ? "Loading…" : "Not signed in");

  return (
    <div className="flex h-screen bg-background text-foreground overflow-hidden">
      <aside className="w-64 border-r border-border bg-surface flex-col hidden md:flex">
        <div className="p-6 border-b border-border/50">
          <div className="font-bold text-xl text-white tracking-tight flex items-center gap-2">
            <span className="w-8 h-8 rounded-lg bg-primary-500/20 text-primary-500 flex items-center justify-center font-black">
              A
            </span>
            {title}
          </div>
        </div>

        <nav className="flex-1 p-4 space-y-2 overflow-y-auto">
          {items.map((item) => {
            const active =
              pathname === item.href || pathname.startsWith(`${item.href}/`);
            return (
              <Link
                key={item.href}
                href={item.href}
                className={`flex items-center gap-3 px-3 py-2.5 rounded-lg transition-all duration-200 ${
                  active
                    ? "bg-primary-500/10 text-primary-400 font-medium border border-primary-500/20"
                    : "text-gray-400 hover:bg-surface-hover hover:text-white"
                }`}
              >
                {item.icon}
                <span>{item.label}</span>
              </Link>
            );
          })}
        </nav>

        <div className="p-4 border-t border-border/50">
          {user?.mfa_enabled && (
            <div
              className="flex items-center gap-2 px-3 py-2 mb-2 text-xs text-emerald-400"
              title="Your typing rhythm is enrolled as a second authentication factor."
            >
              <ShieldCheck size={14} />
              Biometric factor active
            </div>
          )}
          <button
            type="button"
            onClick={() => void signOut()}
            className="flex items-center gap-3 px-3 py-2.5 text-red-400 hover:bg-red-500/10 rounded-lg transition-colors w-full cursor-pointer font-medium"
          >
            <LogOut size={20} />
            <span>Sign out</span>
          </button>
        </div>
      </aside>

      <div className="flex-1 flex flex-col min-w-0 overflow-hidden">
        <header className="h-16 border-b border-border bg-surface/50 backdrop-blur-sm flex items-center justify-end px-6 sticky top-0 z-10">
          <div className="flex items-center gap-4">
            <button
              type="button"
              className="p-2 text-gray-400 hover:text-white transition-colors relative"
              aria-label="Notifications"
            >
              <Bell size={20} />
            </button>
            <div className="flex items-center gap-3 pl-4 border-l border-border">
              <div className="text-right hidden sm:block">
                <div className="text-sm font-medium text-white">
                  {displayName}
                </div>
                <div className="text-xs text-primary-400 font-medium">
                  {user?.role ?? roleLabel}
                </div>
              </div>
              <div className="w-10 h-10 rounded-full bg-primary-500/20 text-primary-500 flex items-center justify-center border border-primary-500/30">
                <User size={20} />
              </div>
            </div>
          </div>
        </header>

        <main className="flex-1 overflow-y-auto p-4 sm:p-6 lg:p-8">
          {children}
        </main>
      </div>
    </div>
  );
}
