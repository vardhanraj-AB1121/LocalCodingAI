/** Stage 11: allowlisted same-origin API proxy. Never accepts arbitrary URLs. */
export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const backend = process.env.LOCALAI_BACKEND_URL ?? "http://127.0.0.1:8000";
const ID = /^[a-f0-9]{32}$/;
type Context = { params: Promise<{ path: string[] }> };
type Method = "GET" | "POST";

function allowed(p: string[], method: Method): boolean {
  if (method === "GET") {
    return (p.length === 1 && ["projects", "runs"].includes(p[0])) ||
      (p.length === 2 && p[0] === "runs" && ID.test(p[1]));
  }
  return (p.length === 1 && p[0] === "runs") ||
    (p.length === 3 && p[0] === "runs" && ID.test(p[1]) &&
      ["draft-next", "authorize"].includes(p[2]));
}

async function forward(req: Request, ctx: Context, method: Method): Promise<Response> {
  const { path } = await ctx.params;
  if (!allowed(path, method)) return Response.json({ detail: "Unknown builder endpoint" }, { status: 404 });
  let body: string | undefined;
  if (method === "POST") {
    const origin = req.headers.get("origin");
    const host = req.headers.get("host");
    try {
      if (!origin || !host || new URL(origin).host !== host) {
        return Response.json({ detail: "Same-origin browser request required" }, { status: 403 });
      }
    } catch { return Response.json({ detail: "Invalid origin" }, { status: 403 }); }
    if (!req.headers.get("content-type")?.includes("application/json")) {
      return Response.json({ detail: "JSON body required" }, { status: 415 });
    }
    body = await req.text();
    if (body.length > 9000) return Response.json({ detail: "Request too long" }, { status: 413 });
  }
  try {
    const upstream = await fetch(`${backend}/builder/${path.map(encodeURIComponent).join("/")}`, {
      method, body, cache: "no-store", signal: req.signal,
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    });
    return new Response(await upstream.text(), { status: upstream.status, headers: {
      "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store",
      "X-Content-Type-Options": "nosniff",
    }});
  } catch {
    return Response.json({ detail: "Cannot reach local FastAPI Stage 11 service" }, { status: 502 });
  }
}

export function GET(req: Request, ctx: Context) { return forward(req, ctx, "GET"); }
export function POST(req: Request, ctx: Context) { return forward(req, ctx, "POST"); }
