/**
 * Server-side proxy between the browser and the backend.
 *
 * The browser only ever talks to the origin it loaded the page from, and this
 * handler forwards the call to the backend and relays the reply, cookies
 * included.
 *
 * Calling the backend directly from the browser looked fine but quietly broke
 * sessions. The backend would set its cookie for whichever host it was reached
 * on, so a page served from localhost received a cookie scoped to 127.0.0.1,
 * could not read it back, and behaved as though the user had never signed in.
 * A rewrite in next.config was not enough either: Next answered with a 307 to
 * the backend's absolute URL, which put the browser back on the other origin.
 * Proxying here keeps every request first-party, so the site works unchanged at
 * localhost, 127.0.0.1, a LAN address, or through a tunnel, and needs no CORS.
 */
import { NextRequest, NextResponse } from "next/server";

const BACKEND = process.env.BACKEND_ORIGIN || "http://127.0.0.1:8000";

/** Headers that belong to the hop, not the message. */
const HOP_BY_HOP = new Set([
  "connection",
  "keep-alive",
  "transfer-encoding",
  "upgrade",
  "proxy-authenticate",
  "proxy-authorization",
  "te",
  "trailer",
  "host",
  "content-length",
]);

async function forward(request: NextRequest, path: string[]) {
  const search = request.nextUrl.search || "";
  // The backend mounts its routers with trailing slashes; preserve whatever the
  // caller asked for rather than normalising it away.
  const trailing = request.nextUrl.pathname.endsWith("/") ? "/" : "";
  const target = `${BACKEND}/api/${path.join("/")}${trailing}${search}`;

  const headers = new Headers();
  request.headers.forEach((value, key) => {
    if (!HOP_BY_HOP.has(key.toLowerCase())) headers.set(key, value);
  });

  const method = request.method;
  const hasBody = method !== "GET" && method !== "HEAD";

  let upstream: Response;
  try {
    upstream = await fetch(target, {
      method,
      headers,
      body: hasBody ? await request.arrayBuffer() : undefined,
      redirect: "manual",
      cache: "no-store",
    });
  } catch {
    return NextResponse.json(
      {
        detail:
          "The backend is not responding. Start it and try again: run " +
          "start-backend.bat, or from the backend folder run " +
          "uvicorn main:app --host 127.0.0.1 --port 8000",
      },
      { status: 503 },
    );
  }

  const body = await upstream.arrayBuffer();
  const out = new NextResponse(body, { status: upstream.status });

  upstream.headers.forEach((value, key) => {
    const lower = key.toLowerCase();
    if (HOP_BY_HOP.has(lower) || lower === "content-encoding") return;
    // Set-Cookie must be relayed one header at a time so multiple cookies
    // survive; append rather than set.
    if (lower === "set-cookie") return;
    out.headers.set(key, value);
  });

  // Undici exposes the individual Set-Cookie values here; fall back to the
  // combined header if the runtime does not provide it.
  const raw = (upstream.headers as unknown as { getSetCookie?: () => string[] })
    .getSetCookie?.();
  if (raw && raw.length) {
    for (const cookie of raw) out.headers.append("set-cookie", cookie);
  } else {
    const single = upstream.headers.get("set-cookie");
    if (single) out.headers.append("set-cookie", single);
  }

  return out;
}

type Ctx = { params: Promise<{ path: string[] }> };

export async function GET(request: NextRequest, ctx: Ctx) {
  return forward(request, (await ctx.params).path);
}
export async function POST(request: NextRequest, ctx: Ctx) {
  return forward(request, (await ctx.params).path);
}
export async function PUT(request: NextRequest, ctx: Ctx) {
  return forward(request, (await ctx.params).path);
}
export async function PATCH(request: NextRequest, ctx: Ctx) {
  return forward(request, (await ctx.params).path);
}
export async function DELETE(request: NextRequest, ctx: Ctx) {
  return forward(request, (await ctx.params).path);
}
export async function HEAD(request: NextRequest, ctx: Ctx) {
  return forward(request, (await ctx.params).path);
}
export async function OPTIONS(request: NextRequest, ctx: Ctx) {
  return forward(request, (await ctx.params).path);
}

export const dynamic = "force-dynamic";
export const runtime = "nodejs";
