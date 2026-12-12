/** Same-origin, allowlisted proxy to the local Stage 13 FastAPI service. */
export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const backend = process.env.LOCALAI_BACKEND_URL ?? "http://127.0.0.1:8000";
const PROJECT = /^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$/;
type Ctx = { params: Promise<{ path: string[] }> };
type Method = "GET" | "POST" | "DELETE";

function allowed(parts: string[], method: Method): boolean {
  if (method === "GET") {
    return (parts.length === 1 && parts[0] === "projects") ||
      (parts.length === 2 && ["project", "brief", "timeline", "notes"].includes(parts[0]) && PROJECT.test(parts[1]));
  }
  if (method === "POST") {
    return parts.length === 1 && ["index", "notes", "ask"].includes(parts[0]);
  }
  return parts.length === 3 && parts[0] === "notes" &&
    PROJECT.test(parts[1]) && /^[1-9][0-9]{0,9}$/.test(parts[2]);
}

async function forward(req: Request, ctx: Ctx, method: Method): Promise<Response> {
  const { path } = await ctx.params;
  if (!allowed(path, method)) {
    return Response.json({ detail: "Unknown context endpoint" }, { status: 404 });
  }
  let body: string | undefined;
  if (method !== "GET") {
    const origin = req.headers.get("origin");
    const host = req.headers.get("host");
    try {
      if (!origin || !host || new URL(origin).host !== host) {
        return Response.json({ detail: "Same-origin request required" }, { status: 403 });
      }
    } catch {
      return Response.json({ detail: "Invalid origin" }, { status: 403 });
    }
    if (method === "POST") {
      if (!req.headers.get("content-type")?.includes("application/json")) {
        return Response.json({ detail: "JSON required" }, { status: 415 });
      }
      body = await req.text();
      if (body.length > 7500) {
        return Response.json({ detail: "Request too large" }, { status: 413 });
      }
    }
  }
  try {
    const res = await fetch(`${backend}/context/${path.map(encodeURIComponent).join("/")}`, {
      method, body, cache: "no-store", signal: req.signal,
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    });
    return new Response(await res.text(), {
      status: res.status,
      headers: { "Content-Type": "application/json; charset=utf-8",
        "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff" },
    });
  } catch {
    return Response.json({ detail: "Cannot reach local FastAPI Stage 13 service" }, { status: 502 });
  }
}

export function GET(req: Request, ctx: Ctx) { return forward(req, ctx, "GET"); }
export function POST(req: Request, ctx: Ctx) { return forward(req, ctx, "POST"); }
export function DELETE(req: Request, ctx: Ctx) { return forward(req, ctx, "DELETE"); }
