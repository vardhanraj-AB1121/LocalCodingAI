/** Separate, allowlisted Stage 9 proxy. Do not expose arbitrary backend URLs. */
export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const backend = process.env.LOCALAI_BACKEND_URL ?? "http://127.0.0.1:8000";
const runId = /^[a-f0-9]{32}$/;
type Context = { params: Promise<{ path: string[] }> };
type Method = "GET" | "POST";

function allowed(path: string[], method: Method): boolean {
  if (method === "GET") {
    return (path.length === 1 && ["projects", "runs"].includes(path[0])) ||
      (path.length === 2 && path[0] === "runs" && runId.test(path[1]));
  }
  return (path.length === 1 && path[0] === "runs") ||
    (path.length === 3 && path[0] === "runs" && runId.test(path[1]) &&
      ["authorize", "cancel", "rearm"].includes(path[2]));
}

async function forward(request: Request, context: Context, method: Method): Promise<Response> {
  const { path } = await context.params;
  if (!allowed(path, method)) return Response.json({ error: "Unknown autopilot endpoint" }, { status: 404 });
  let body: string | undefined;
  if (method === "POST") {
    const origin = request.headers.get("origin");
    const host = request.headers.get("host");
    try {
      if (!origin || !host || new URL(origin).host !== host) {
        return Response.json({ error: "Same-origin browser request required" }, { status: 403 });
      }
    } catch { return Response.json({ error: "Invalid browser origin" }, { status: 403 }); }
    if (!request.headers.get("content-type")?.includes("application/json")) {
      return Response.json({ error: "JSON body required" }, { status: 415 });
    }
    body = await request.text();
    if (body.length > 12000) return Response.json({ error: "Request too long" }, { status: 413 });
  }
  try {
    const upstream = await fetch(`${backend}/autopilot/${path.map(encodeURIComponent).join("/")}`, {
      method, body, cache: "no-store", signal: request.signal,
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    });
    return new Response(await upstream.text(), { status: upstream.status, headers: {
      "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store",
      "X-Content-Type-Options": "nosniff",
    }});
  } catch {
    return Response.json({ error: "Cannot reach local FastAPI autopilot service" }, { status: 502 });
  }
}

export function GET(request: Request, context: Context) { return forward(request, context, "GET"); }
export function POST(request: Request, context: Context) { return forward(request, context, "POST"); }
