/** Stage 8 local-only API proxy. Explicit allowlist and same-origin POST check. */
export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const backend = process.env.LOCALAI_BACKEND_URL ?? "http://127.0.0.1:8000";
const taskId = /^[a-f0-9]{32}$/;
const actions = new Set([
  "approve-edit", "refresh-edit", "retry-draft", "prepare-test",
  "approve-test", "refresh-test", "repair", "cancel-test", "finish-unverified",
]);
type Context = { params: Promise<{ path: string[] }> };
type Method = "GET" | "POST";

function allowed(path: string[], method: Method) {
  if (method === "GET") {
    return (path.length === 1 && ["projects", "tasks"].includes(path[0])) ||
      (path.length === 2 && path[0] === "tasks" && taskId.test(path[1]));
  }
  return (path.length === 1 && path[0] === "tasks") ||
    (path.length === 3 && path[0] === "tasks" && taskId.test(path[1]) && actions.has(path[2]));
}

async function forward(request: Request, context: Context, method: Method) {
  const { path } = await context.params;
  if (!allowed(path, method)) return Response.json({ error: "Unknown agent endpoint" }, { status: 404 });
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
    if (body.length > 10000) return Response.json({ error: "Request too long" }, { status: 413 });
  }
  try {
    const upstream = await fetch(`${backend}/agent/${path.map(encodeURIComponent).join("/")}`, {
      method, body, cache: "no-store", signal: request.signal,
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    });
    return new Response(await upstream.text(), {
      status: upstream.status,
      headers: { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff" },
    });
  } catch {
    return Response.json({ error: "Cannot reach local FastAPI agent service" }, { status: 502 });
  }
}
export function GET(request: Request, context: Context) { return forward(request, context, "GET"); }
export function POST(request: Request, context: Context) { return forward(request, context, "POST"); }
