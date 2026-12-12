/** Stage 12: same-origin, allowlisted proxy for the local repair API. */
export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const backend = process.env.LOCALAI_BACKEND_URL ?? "http://127.0.0.1:8000";
const ID = /^[a-f0-9]{32}$/;
const PROJECT = /^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$/;
type Context = { params: Promise<{ path: string[] }> };
type Method = "GET" | "POST";

function allowed(path: string[], method: Method): boolean {
  if (method === "GET") {
    return (path.length === 1 && ["projects", "runs"].includes(path[0])) ||
      (path.length === 2 && path[0] === "files" && PROJECT.test(path[1])) ||
      (path.length === 2 && path[0] === "runs" && ID.test(path[1]));
  }
  return (path.length === 1 && path[0] === "runs") ||
    (path.length === 3 && path[0] === "runs" && ID.test(path[1]) &&
      ["authorize", "cancel"].includes(path[2]));
}

async function forward(req: Request, ctx: Context, method: Method): Promise<Response> {
  const { path } = await ctx.params;
  if (!allowed(path, method)) {
    return Response.json({ detail: "Unknown repair endpoint" }, { status: 404 });
  }
  let body: string | undefined;
  if (method === "POST") {
    const origin = req.headers.get("origin");
    const host = req.headers.get("host");
    try {
      if (!origin || !host || new URL(origin).host !== host) {
        return Response.json({ detail: "Same-origin request required" }, { status: 403 });
      }
    } catch {
      return Response.json({ detail: "Invalid origin" }, { status: 403 });
    }
    if (!req.headers.get("content-type")?.includes("application/json")) {
      return Response.json({ detail: "JSON required" }, { status: 415 });
    }
    body = await req.text();
    if (body.length > 9000) return Response.json({ detail: "Request too large" }, { status: 413 });
  }
  try {
    const res = await fetch(`${backend}/repair/${path.map(encodeURIComponent).join("/")}`, {
      method, body, cache: "no-store", signal: req.signal,
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    });
    return new Response(await res.text(), { status: res.status, headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
    }});
  } catch {
    return Response.json({ detail: "Cannot reach local FastAPI Stage 12 service" }, { status: 502 });
  }
}

export function GET(req: Request, ctx: Context) { return forward(req, ctx, "GET"); }
export function POST(req: Request, ctx: Context) { return forward(req, ctx, "POST"); }
