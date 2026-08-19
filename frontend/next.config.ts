import type { NextConfig } from "next";

/**
 * The browser talks to the API on the *same origin* it loaded the page from,
 * and Next forwards those calls to the backend.
 *
 * Calling the backend directly on another origin looked fine but quietly broke
 * sessions: the backend would set its cookie for 127.0.0.1 while the page was
 * served from localhost, so the browser stored a cookie the page could not
 * read and the user appeared signed out. Proxying keeps the cookie first-party,
 * removes the need for CORS entirely, and means the site works whether it is
 * opened at localhost, 127.0.0.1, a LAN address, or through a tunnel.
 */
const BACKEND = process.env.BACKEND_ORIGIN || "http://127.0.0.1:8000";

const nextConfig: NextConfig = {
  allowedDevOrigins: ["192.168.8.100"],
  // The API routers are mounted with trailing slashes. Next would otherwise
  // answer /api/exams/ with a 308 to /api/exams, the backend would redirect it
  // back, and the call would never arrive.
  skipTrailingSlashRedirect: true,
  async rewrites() {
    return [
      { source: "/uploads/:path*", destination: `${BACKEND}/uploads/:path*` },
    ];
  },
};

export default nextConfig;
