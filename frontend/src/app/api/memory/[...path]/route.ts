/** Local-only, same-origin proxy from the browser to FastAPI's memory endpoints. */
export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const backend = process.env.LOCALAI_BACKEND_URL ?? "http://127.0.0.1:8000";
const allowedRoots = new Set(["conversations", "preferences", "notes"]);
const MAX_BODY_LENGTH = 8_000_000;

type Context = { params: Promise<{ path: string[] }> };

async function forward(request: Request, context: Context, method: "GET" | "PUT" | "POST" | "DELETE") {
  const { path } = await context.params;
  if (!path.length || !allowedRoots.has(path[0]) || path.length > 2) {
    return Response.json({ error: "Invalid memory route" }, { status: 404 });
  }

  // Browser requests should originate from this local frontend.
  if (method !== "GET") {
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
  if (method === "PUT" || method === "POST") {
    if (!request.headers.get("content-type")?.includes("application/json")) {
      return Response.json({ error: "Expected JSON request" }, { status: 415 });
    }
    body = await request.text();
    if (body.length > MAX_BODY_LENGTH) {
      return Response.json({ error: "Memory request too large" }, { status: 413 });
    }
  }

  const url = `${backend}/memory/${path.map(encodeURIComponent).join("/")}${new URL(request.url).search}`;
  try {
    const upstream = await fetch(url, {
      method,
      body,
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      cache: "no-store",
      signal: request.signal,
    });
    const content = upstream.status === 204 ? null : await upstream.text();
    return new Response(content, {
      status: upstream.status,
      headers: {
        "Content-Type": "application/json; charset=utf-8",
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
      },
    });
  } catch {
    return Response.json({ error: "Cannot connect to the local FastAPI memory service" }, { status: 502 });
  }
}

export function GET(request: Request, context: Context) { return forward(request, context, "GET"); }
export function PUT(request: Request, context: Context) { return forward(request, context, "PUT"); }
export function POST(request: Request, context: Context) { return forward(request, context, "POST"); }
export function DELETE(request: Request, context: Context) { return forward(request, context, "DELETE"); }
