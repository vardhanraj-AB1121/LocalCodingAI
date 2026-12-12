/** Stage 5: strict allowlist proxy for local, approval-based file tools. */
export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const backend = process.env.LOCALAI_BACKEND_URL ?? "http://127.0.0.1:8000";
const projectName = /^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$/;
type Context = { params: Promise<{ path: string[] }> };
type Method = "GET" | "POST";

function permitted(path: string[], method: Method): boolean {
  if (method === "GET") {
    return (path.length === 1 && path[0] === "projects") ||
      (path.length === 2 && ["tree", "read"].includes(path[0]) && projectName.test(path[1]));
  }
  return path.length === 1 && ["preview", "apply"].includes(path[0]);
}

async function forward(request: Request, context: Context, method: Method) {
  const { path } = await context.params;
  if (!permitted(path, method)) {
    return Response.json({ error: "Unknown file operation" }, { status: 404 });
  }

  let body: string | undefined;
  if (method === "POST") {
    // Mutations require a real same-origin browser request. No wildcard CORS.
    const origin = request.headers.get("origin");
    const host = request.headers.get("host");
    try {
      if (!origin || !host || new URL(origin).host !== host) {
        return Response.json({ error: "Same-origin request required" }, { status: 403 });
      }
    } catch {
      return Response.json({ error: "Invalid Origin" }, { status: 403 });
    }
    if (!request.headers.get("content-type")?.includes("application/json")) {
      return Response.json({ error: "Expected JSON request" }, { status: 415 });
    }
    body = await request.text();
    if (body.length > 350_000) {
      return Response.json({ error: "File request too large" }, { status: 413 });
    }
  }

  const url = `${backend}/files/${path.map(encodeURIComponent).join("/")}${new URL(request.url).search}`;
  try {
    const upstream = await fetch(url, {
      method,
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body,
      cache: "no-store",
      signal: request.signal,
    });
    return new Response(await upstream.text(), {
      status: upstream.status,
      headers: { "Content-Type": "application/json; charset=utf-8",
                 "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff" },
    });
  } catch {
    return Response.json({ error: "Cannot connect to the FastAPI file tools" }, { status: 502 });
  }
}

export function GET(request: Request, context: Context) { return forward(request, context, "GET"); }
export function POST(request: Request, context: Context) { return forward(request, context, "POST"); }
