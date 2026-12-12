/** Stage 6 proxy: only local terminal API routes; no arbitrary URLs or commands. */
export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const backend = process.env.LOCALAI_BACKEND_URL ?? "http://127.0.0.1:8000";
const projectName = /^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$/;
const jobId = /^[a-f0-9]{32}$/;
type Context = { params: Promise<{ path: string[] }> };
type Method = "GET" | "POST";

function allowed(path: string[], method: Method): boolean {
  if (method === "GET") {
    return (path.length === 1 && ["projects", "jobs"].includes(path[0])) ||
      (path.length === 2 && path[0] === "presets" && projectName.test(path[1])) ||
      (path.length === 2 && path[0] === "jobs" && jobId.test(path[1]));
  }
  return (path.length === 1 && ["preview", "apply"].includes(path[0])) ||
    (path.length === 3 && path[0] === "jobs" && jobId.test(path[1]) &&
      ["cancel", "diagnose"].includes(path[2]));
}

async function forward(request: Request, context: Context, method: Method) {
  const { path } = await context.params;
  if (!allowed(path, method)) {
    return Response.json({ error: "Unknown terminal operation" }, { status: 404 });
  }
  let body: string | undefined;
  if (method === "POST") {
    const origin = request.headers.get("origin");
    const host = request.headers.get("host");
    try {
      if (!origin || !host || new URL(origin).host !== host) {
        return Response.json({ error: "Same-origin browser request required" }, { status: 403 });
      }
    } catch {
      return Response.json({ error: "Invalid browser origin" }, { status: 403 });
    }
    if (!request.headers.get("content-type")?.includes("application/json")) {
      return Response.json({ error: "JSON request required" }, { status: 415 });
    }
    body = await request.text();
    if (body.length > 8000) {
      return Response.json({ error: "Request too large" }, { status: 413 });
    }
  }
  const url = `${backend}/terminal/${path.map(encodeURIComponent).join("/")}${new URL(request.url).search}`;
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
      headers: {
        "Content-Type": "application/json; charset=utf-8",
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
      },
    });
  } catch {
    return Response.json({ error: "Cannot reach local FastAPI terminal service" }, { status: 502 });
  }
}

export function GET(request: Request, context: Context) {
  return forward(request, context, "GET");
}
export function POST(request: Request, context: Context) {
  return forward(request, context, "POST");
}
