"use client";

/**
 * Authentication context.
 *
 * Replaces the pattern where every layout hardcoded a placeholder name
 * ("John Doe") and the exam page hardcoded `student_id = "stu-001"` for every
 * submission — meaning all results were filed against one account.
 *
 * The identity here always comes from `GET /api/auth/me`, i.e. from the server's
 * view of the session cookie. Nothing about the user is trusted from client
 * storage, so a tampered local value cannot change who the app thinks you are.
 */

import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";
import { useRouter } from "next/navigation";

import {
  ApiError,
  type Role,
  type User,
  getCurrentUser,
  logout as apiLogout,
} from "@/lib/api";

interface AuthState {
  user: User | null;
  loading: boolean;
  error: string | null;
}

interface AuthContextValue extends AuthState {
  /** Re-read the session from the server. */
  refresh: () => Promise<User | null>;
  /** Sign out and redirect. */
  signOut: (redirectTo?: string) => Promise<void>;
  /** Adopt a user returned by a login call, avoiding an extra round trip. */
  setUser: (user: User | null) => void;
  hasRole: (...roles: Role[]) => boolean;
  isStaff: boolean;
}

const AuthContext = createContext<AuthContextValue | null>(null);

const LOGIN_ROUTE_BY_ROLE: Record<Role, string> = {
  Student: "/student/login",
  Lecturer: "/staff/login",
  Admin: "/admin/login",
};

export function AuthProvider({
  children,
  /** Role this subtree requires. When set, a mismatch redirects to its login. */
  requireRole,
}: {
  children: React.ReactNode;
  requireRole?: Role;
}) {
  const router = useRouter();
  const [state, setState] = useState<AuthState>({
    user: null,
    loading: true,
    error: null,
  });

  const load = useCallback(async (): Promise<User | null> => {
    try {
      const user = await getCurrentUser();
      setState({ user, loading: false, error: null });
      return user;
    } catch (error) {
      const message =
        error instanceof ApiError
          ? error.detail
          : "Could not verify your session.";
      // A 401 is the normal "not signed in" case, not an error to display.
      const isUnauthenticated =
        error instanceof ApiError && (error.status === 401 || error.status === 403);
      setState({
        user: null,
        loading: false,
        error: isUnauthenticated ? null : message,
      });
      return null;
    }
  }, []);

  useEffect(() => {
    let active = true;
    load().then((user) => {
      if (!active) return;
      if (requireRole && !user) {
        router.replace(LOGIN_ROUTE_BY_ROLE[requireRole]);
        return;
      }
      // Signed in, but into the wrong portal for this subtree.
      if (requireRole && user && user.role !== requireRole) {
        if (user.role === "Admin" && requireRole === "Lecturer") return; // admins may view staff pages
        router.replace(LOGIN_ROUTE_BY_ROLE[requireRole]);
      }
    });
    return () => {
      active = false;
    };
  }, [load, requireRole, router]);

  const signOut = useCallback(
    async (redirectTo = "/") => {
      await apiLogout().catch(() => undefined);
      setState({ user: null, loading: false, error: null });
      router.replace(redirectTo);
    },
    [router],
  );

  const setUser = useCallback((user: User | null) => {
    setState({ user, loading: false, error: null });
  }, []);

  const hasRole = useCallback(
    (...roles: Role[]) => (state.user ? roles.includes(state.user.role) : false),
    [state.user],
  );

  const value = useMemo<AuthContextValue>(
    () => ({
      ...state,
      refresh: load,
      signOut,
      setUser,
      hasRole,
      isStaff: state.user
        ? state.user.role === "Lecturer" || state.user.role === "Admin"
        : false,
    }),
    [state, load, signOut, setUser, hasRole],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth must be used inside an <AuthProvider>.");
  }
  return context;
}

/**
 * The signed-in user, or `null` while loading.
 *
 * Convenience for components that only need the identity and would otherwise
 * destructure `useAuth()` just to reach `.user`.
 */
export function useCurrentUser(): User | null {
  return useAuth().user;
}
