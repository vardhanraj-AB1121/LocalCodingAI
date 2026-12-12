/** Same-origin local proxy for Stage 4. Existing Stage 2/3 API routes are untouched. */
export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const backend = process.env.LOCALAI_BACKEND_URL ?? "http://127.0.0.1:8000";
type Context = { params: Promise<{ path: string[] }> };

function permitted(path: string[], method: "GET" | "POST") {
  if (method === "GET") return path.length === 1 && path[0] === "projects" ||
    path.length === 2 && path[0] === "summary" && /^[a-zA-Z0-9][a-zA-Z0-9._-]{0,79}$/.test(path[1]);
  return path.length === 1 && ["index", "search"].includes(path[0]) ||
    path.length === 2 && path[0] === "chat" && path[1] === "stream";
}

async function forward(request: Request, context: Context, method: "GET" | "POST") {
  const { path } = await context.params;
  if (!permitted(path, method)) return Response.json({ error: "Unknown repository route" }, { status: 404 });
  if (method === "POST") {
    const origin = request.headers.get("origin");
    if (origin) {
      try {
        if (new URL(origin).host !== request.headers.get("host")) {
          return Response.json({ error: "Cross-origin request rejected" }, { status: 403 });
        }
      } catch {
        return Response.json({ error: "Invalid Origin" }, { status: 403 });
      }
    }
  }
  let body: string | undefined;
  if (method === "POST") {
    if (!request.headers.get("content-type")?.includes("application/json")) {
      return Response.json({ error: "Expected JSON" }, { status: 415 });
    }
    body = await request.text();
    if (body.length > 25_000) return Response.json({ error: "Request too large" }, { status: 413 });
  }
  try {
    const upstream = await fetch(`${backend}/repository/${path.map(encodeURIComponent).join("/")}`, {
      method,
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body,
      cache: "no-store",
      signal: request.signal,
    });
    if (path[0] === "chat" && upstream.ok && upstream.body) {
      return new Response(upstream.body, {
        status: 200,
        headers: { "Content-Type": "application/x-ndjson; charset=utf-8",
                   "Cache-Control": "no-store, no-transform", "X-Content-Type-Options": "nosniff" },
      });
    }
    return new Response(await upstream.text(), {
      status: upstream.status,
      headers: { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" },
    });
  } catch {
    return Response.json({ error: "Cannot connect to FastAPI repository API" }, { status: 502 });
  }
}

export function GET(request: Request, context: Context) { return forward(request, context, "GET"); }
export function POST(request: Request, context: Context) { return forward(request, context, "POST"); }
