/** Local-only allowlisted Stage 14 Next.js proxy; no arbitrary external destinations. */
export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const BACKEND = process.env.LOCALAI_BACKEND_URL ?? "http://127.0.0.1:8000";
type Ctx = { params: Promise<{ path: string[] }> };

async function forward(request: Request, ctx: Ctx, method: "GET" | "POST"): Promise<Response> {
  const { path } = await ctx.params;
  const endpoint = path.length === 1 ? path[0] : "";
  if (!((method === "GET" && ["health", "history"].includes(endpoint)) ||
        (method === "POST" && endpoint === "benchmark"))) {
    return Response.json({ detail: "Unknown performance endpoint" }, { status: 404 });
  }
  let body: string | undefined;
  if (method === "POST") {
    const origin = request.headers.get("origin");
    const host = request.headers.get("host");
    try {
      if (!origin || !host || new URL(origin).host !== host) {
        return Response.json({ detail: "Same-origin request required" }, { status: 403 });
      }
    } catch {
      return Response.json({ detail: "Invalid origin" }, { status: 403 });
    }
    if (!request.headers.get("content-type")?.includes("application/json")) {
      return Response.json({ detail: "JSON required" }, { status: 415 });
    }
    body = await request.text();
    if (body.length > 500) {
      return Response.json({ detail: "Request too large" }, { status: 413 });
    }
  }
  try {
    const upstream = await fetch(`${BACKEND.replace(/\/$/, "")}/performance/${endpoint}`, {
      method, body, cache: "no-store", signal: request.signal,
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    });
    return new Response(await upstream.text(), {
      status: upstream.status,
      headers: { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store",
                 "X-Content-Type-Options": "nosniff" },
    });
  } catch {
    return Response.json({ detail: "Cannot reach the local Stage 14 FastAPI service" }, { status: 502 });
  }
}

export function GET(request: Request, ctx: Ctx) { return forward(request, ctx, "GET"); }
export function POST(request: Request, ctx: Ctx) { return forward(request, ctx, "POST"); }
