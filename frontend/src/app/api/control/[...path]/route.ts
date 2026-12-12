/** Read-only, allowlisted local proxy; no user-controlled URLs or commands. */
export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const BACKEND = process.env.LOCALAI_BACKEND_URL ?? "http://127.0.0.1:8000";
type Context = { params: Promise<{ path: string[] }> };

export async function GET(_request: Request, context: Context): Promise<Response> {
  const { path } = await context.params;
  if (path.length !== 1 || path[0] !== "report") {
    return Response.json({ detail: "Unknown control center endpoint" }, { status: 404 });
  }
  let upstreamUrl: URL;
  try {
    const base = new URL(BACKEND);
    if (base.protocol !== "http:" || !["localhost", "127.0.0.1", "[::1]"].includes(base.hostname)
        || base.username || base.password || base.pathname !== "/" || base.search || base.hash) {
      throw new Error("non-local backend");
    }
    upstreamUrl = new URL("/control/report", base);
  } catch {
    return Response.json({ detail: "Local backend URL configuration required" }, { status: 500 });
  }
  try {
    const response = await fetch(upstreamUrl, { method: "GET", cache: "no-store", signal: AbortSignal.timeout(14000) });
    return new Response(await response.text(), {
      status: response.status,
      headers: {
        "Content-Type": "application/json; charset=utf-8",
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
      },
    });
  } catch {
    return Response.json({ detail: "Cannot reach the local FastAPI backend at 127.0.0.1:8000" }, { status: 502 });
  }
}
