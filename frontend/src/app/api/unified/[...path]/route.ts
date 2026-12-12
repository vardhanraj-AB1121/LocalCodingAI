/** Same-origin, allowlisted proxy to the local FastAPI unified controller. */
export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const backend = process.env.LOCALAI_BACKEND_URL ?? "http://127.0.0.1:8000";
const ID = /^[a-f0-9]{32}$/;
const KEY = /^[A-Za-z0-9_-]{20,100}$/;
type Context = { params: Promise<{ path: string[] }> };
type Method = "GET" | "POST";

function allowed(p: string[], method: Method): boolean {
  if (method === "GET") {
    return (p.length === 1 && ["projects", "conversations"].includes(p[0])) ||
      (p.length === 2 && p[0] === "conversations" && ID.test(p[1])) ||
      (p.length === 2 && p[0] === "runs" && ID.test(p[1])) ||
      (p.length === 3 && p[0] === "runs" && ID.test(p[1]) && p[2] === "file") ||
      (p.length === 2 && p[0] === "artifacts" && ID.test(p[1]));
  }
  return (p.length === 1 && ["grant", "conversations", "projects", "send"].includes(p[0])) ||
    (p.length === 3 && p[0] === "runs" && ID.test(p[1]) && p[2] === "cancel");
}

function sameOrigin(req: Request): boolean {
  try {
    const origin = req.headers.get("origin");
    const host = req.headers.get("host");
    return !!origin && !!host && new URL(origin).host === host;
  } catch { return false; }
}

async function forward(req: Request, ctx: Context, method: Method): Promise<Response> {
  const { path } = await ctx.params;
  if (!allowed(path, method)) return Response.json({ detail: "Unknown unified endpoint" }, { status: 404 });
  const query = new URL(req.url).searchParams;
  const nextQuery = new URLSearchParams();
  if (path[0] === "artifacts") {
    if (!KEY.test(query.get("key") ?? "")) return Response.json({ detail: "Invalid artifact key" }, { status: 400 });
    nextQuery.set("key", query.get("key")!);
  } else if (path[0] === "runs" && path[2] === "file") {
    const filename = query.get("path") ?? "";
    if (!filename || filename.length > 350) return Response.json({ detail: "Invalid file" }, { status: 400 });
    nextQuery.set("path", filename);
  }
  let body: string | undefined;
  if (method === "POST") {
    if (!sameOrigin(req)) return Response.json({ detail: "Same-origin request required" }, { status: 403 });
    if (!req.headers.get("content-type")?.includes("application/json"))
      return Response.json({ detail: "JSON request required" }, { status: 415 });
    body = await req.text();
    if (body.length > 150_000) return Response.json({ detail: "Request too large" }, { status: 413 });
  }
  try {
    const uri = `${backend}/unified/${path.map(encodeURIComponent).join("/")}${nextQuery.size ? `?${nextQuery}` : ""}`;
    const upstream = await fetch(uri, {
      method, body, cache: "no-store", signal: req.signal,
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    });
    if (path[0] === "artifacts" && upstream.ok) {
      return new Response(upstream.body, {
        status: upstream.status,
        headers: { "Content-Type": "application/zip", "Content-Disposition": upstream.headers.get("content-disposition") ?? "attachment", "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff" },
      });
    }
    return new Response(await upstream.text(), {
      status: upstream.status,
      headers: { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff" },
    });
  } catch {
    return Response.json({ detail: "Local FastAPI Unified service is unavailable" }, { status: 502 });
  }
}

export function GET(req: Request, ctx: Context) { return forward(req, ctx, "GET"); }
export function POST(req: Request, ctx: Context) { return forward(req, ctx, "POST"); }
