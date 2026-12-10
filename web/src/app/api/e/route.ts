// Analytics intake proxy. The browser posts here (same origin, so no CORS and
// no ad-blocker-bait third-party domain); this handler adds what only the edge
// knows (country from Vercel's geo header, the raw User-Agent) plus the shared
// events key, and forwards to the backend. The visitor's IP is never forwarded.
import { NextRequest, NextResponse } from "next/server";
import { backendUrl } from "@/lib/api";

export async function POST(req: NextRequest) {
  const body = await req.text();
  if (body.length > 64_000) return NextResponse.json({ error: "too large" }, { status: 413 });
  try {
    const r = await fetch(`${backendUrl}/api/events`, {
      method: "POST",
      body,
      headers: {
        "content-type": "application/json",
        "x-events-key": process.env.EVENTS_KEY ?? "",
        "x-client-ua": req.headers.get("user-agent") ?? "",
        "x-client-country": req.headers.get("x-vercel-ip-country") ?? "",
        "x-site-host": req.nextUrl.hostname,
      },
      signal: AbortSignal.timeout(8000),
    });
    return new NextResponse(null, { status: r.ok ? 204 : 502 });
  } catch {
    return new NextResponse(null, { status: 502 });
  }
}
