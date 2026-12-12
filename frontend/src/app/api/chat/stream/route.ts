export const runtime = "nodejs";

const backend = process.env.LOCALAI_BACKEND_URL ?? "http://127.0.0.1:8000";

export async function POST(request: Request) {
  // Accept only calls from our own local UI when the browser sends Origin.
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

  if (!request.headers.get("content-type")?.includes("application/json")) {
    return Response.json({ error: "Expected application/json" }, { status: 415 });
  }

  let body: string;
  try {
    body = await request.text();
  } catch {
    return Response.json({ error: "Unable to read request body" }, { status: 400 });
  }

  if (body.length > 250_000) {
    return Response.json({ error: "Request too large" }, { status: 413 });
  }

  try {
    const upstream = await fetch(`${backend}/chat/stream`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body,
      cache: "no-store",
      signal: request.signal,
    });

    if (!upstream.ok || !upstream.body) {
      return Response.json(
        { error: `Backend returned HTTP ${upstream.status}` },
        { status: 502 },
      );
    }

    return new Response(upstream.body, {
      status: 200,
      headers: {
        "Content-Type": "application/x-ndjson; charset=utf-8",
        "Cache-Control": "no-store, no-transform",
        "X-Content-Type-Options": "nosniff",
      },
    });
  } catch {
    return Response.json(
      { error: "Cannot connect to the local FastAPI backend" },
      { status: 502 },
    );
  }
}
