import { NextResponse } from "next/server";
import type { NextRequest } from "next/server";

/**
 * Route guard (Next.js 16 `proxy` convention — formerly `middleware`).
 *
 * The original checked only that a cookie *existed*, which combined with the
 * client's `demo_token_<timestamp>` fallback meant a failed login still granted
 * access to every protected page. This version inspects the JWT's payload:
 * it must be structurally a JWT, carry `typ: "access"` (so the short-lived
 * `mfa_pending` token issued between the password and biometric factors is
 * rejected), name a role appropriate to the route, and not be expired.
 *
 * **This is a UX guard, not the security boundary.** Signature verification
 * needs the signing secret, which belongs on the API and not in the web tier —
 * so a forged payload could pass here. It cannot pass the API: every data route
 * verifies the signature server-side (`decode_access_token`). The worst a forged
 * cookie achieves is rendering an empty shell whose requests all return 401.
 */

type Role = "Student" | "Lecturer" | "Admin";

interface TokenClaims {
  sub?: string;
  role?: string;
  typ?: string;
  exp?: number;
}

/** Decode a JWT payload without verifying it. Returns null if malformed. */
function decodePayload(token: string): TokenClaims | null {
  const parts = token.split(".");
  if (parts.length !== 3) return null;
  try {
    // base64url -> base64, then pad to a multiple of 4.
    const base64 = parts[1].replace(/-/g, "+").replace(/_/g, "/");
    const padded = base64.padEnd(base64.length + ((4 - (base64.length % 4)) % 4), "=");
    const json = atob(padded);
    const claims = JSON.parse(json) as unknown;
    if (!claims || typeof claims !== "object") return null;
    return claims as TokenClaims;
  } catch {
    return null;
  }
}

/** True when the token is a structurally valid, unexpired access token. */
function isUsableSession(token: string | undefined, allowed: Role[]): boolean {
  if (!token) return false;

  const claims = decodePayload(token);
  if (!claims || !claims.sub) return false;

  // An `mfa_pending` token must never unlock a page.
  if (claims.typ !== "access") return false;

  if (typeof claims.exp === "number") {
    // `exp` is in seconds; allow 30s of clock skew.
    if (claims.exp * 1000 < Date.now() - 30_000) return false;
  }

  const role = claims.role;
  if (typeof role !== "string") return false;
  // Admins may use staff routes; nobody else crosses portals.
  if (role === "Admin" && allowed.includes("Lecturer")) return true;
  return allowed.includes(role as Role);
}

const STUDENT_PREFIXES = [
  "/student/dashboard",
  "/student/modules",
  "/student/history",
  "/student/exam",
  "/student/lessons",
  "/student/profile",
];

const LECTURER_PREFIXES = [
  "/lecturer/dashboard",
  "/lecturer/modules",
  "/lecturer/questions",
  "/lecturer/exams",
  "/lecturer/students",
  "/lecturer/reports",
  "/lecturer/corpus",
];

const ADMIN_PREFIXES = [
  "/admin/dashboard",
  "/admin/users",
  "/admin/approvals",
  "/admin/modules",
  "/admin/exams",
  "/admin/reports",
  "/admin/profile",
  "/admin/system",
];

const startsWithAny = (pathname: string, prefixes: string[]) =>
  prefixes.some((prefix) => pathname.startsWith(prefix));

export function proxy(request: NextRequest) {
  const { pathname } = request.nextUrl;

  const studentToken = request.cookies.get("auth_token")?.value;
  const lecturerToken = request.cookies.get("lecturer_token")?.value;
  const adminToken = request.cookies.get("admin_token")?.value;

  const studentSession = isUsableSession(studentToken, ["Student"]);
  const lecturerSession =
    isUsableSession(lecturerToken, ["Lecturer"]) ||
    isUsableSession(adminToken, ["Lecturer"]);
  const adminSession = isUsableSession(adminToken, ["Admin"]);

  /**
   * Send an unauthenticated visitor to a login page, remembering where they were.
   *
   * Only the cookie belonging to the portal being refused is cleared. Clearing
   * every cookie would sign a user out of a portal they are legitimately in:
   * the lecturer exam list links to a student preview route, Next.js prefetches
   * that link, the guard refuses it because there is no student session, and a
   * blanket clear would take the lecturer's own session with it.
   */
  const redirectToLogin = (loginPath: string, staleCookie: string) => {
    const url = new URL(loginPath, request.url);
    if (pathname !== loginPath) url.searchParams.set("next", pathname);
    const response = NextResponse.redirect(url);
    // Clear only the unusable cookie, so a stale or expired token cannot cause a
    // redirect loop between the guard and its own login page.
    if (request.cookies.has(staleCookie)) response.cookies.delete(staleCookie);
    return response;
  };

  if (startsWithAny(pathname, STUDENT_PREFIXES) && !studentSession) {
    return redirectToLogin("/student/login", "auth_token");
  }
  if (startsWithAny(pathname, LECTURER_PREFIXES) && !lecturerSession) {
    return redirectToLogin("/staff/login", "lecturer_token");
  }
  if (startsWithAny(pathname, ADMIN_PREFIXES) && !adminSession) {
    return redirectToLogin("/admin/login", "admin_token");
  }

  // Already signed in? Skip the login form.
  if (
    (pathname === "/student/login" || pathname === "/student/register") &&
    studentSession
  ) {
    return NextResponse.redirect(new URL("/student/dashboard", request.url));
  }
  if (
    (pathname === "/staff/login" || pathname === "/lecturer/register") &&
    lecturerSession
  ) {
    return NextResponse.redirect(new URL("/lecturer/dashboard", request.url));
  }
  if (pathname === "/admin/login" && adminSession) {
    return NextResponse.redirect(new URL("/admin/dashboard", request.url));
  }

  return NextResponse.next();
}

export const config = {
  matcher: ["/student/:path*", "/lecturer/:path*", "/admin/:path*", "/staff/login"],
};
