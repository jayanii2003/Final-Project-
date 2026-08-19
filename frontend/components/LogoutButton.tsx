"use client";

import React from "react";
import { LogOut } from "lucide-react";
import { useRouter } from "next/navigation";

import { logout } from "@/lib/api";

/**
 * Sign-out button.
 *
 * The previous implementation cleared the session by assigning to
 * `document.cookie`. Session cookies are now `httpOnly`, so JavaScript cannot
 * see or clear them — that approach would leave the user signed in while the UI
 * claimed otherwise. Sign-out is a server call that expires the cookies.
 *
 * Prefer the button built into `PortalShell`; this remains for standalone use.
 */
export function LogoutButton() {
  const router = useRouter();
  const [busy, setBusy] = React.useState(false);

  const handleLogout = async () => {
    setBusy(true);
    try {
      await logout();
    } finally {
      router.replace("/");
    }
  };

  return (
    <button
      type="button"
      onClick={() => void handleLogout()}
      disabled={busy}
      className="flex items-center gap-3 px-3 py-2.5 text-red-400 hover:bg-red-500/10 rounded-lg transition-colors w-full cursor-pointer font-medium disabled:opacity-60"
    >
      <LogOut size={20} />
      <span>{busy ? "Signing out…" : "Sign out"}</span>
    </button>
  );
}
