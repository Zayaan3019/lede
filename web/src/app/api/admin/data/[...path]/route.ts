// Authenticated proxy to the backend's /api/admin/*. The admin bearer token
// lives only in this server's environment.
import { NextRequest, NextResponse } from "next/server";
import { isAdmin } from "@/lib/adminAuth";
import { backendUrl } from "@/lib/api";

export const dynamic = "force-dynamic";
const ALLOWED = new Set(["overview", "content", "audience", "realtime", "sessions", "pipeline", "refresh"]);

async function proxy(req: NextRequest, path: string[], method: "GET" | "POST") {
  if (!(await isAdmin())) return NextResponse.json({ error: "unauthorised" }, { status: 401 });
  if (path.length !== 1 || !ALLOWED.has(path[0])) return NextResponse.json({ error: "not found" }, { status: 404 });
  try {
    const r = await fetch(`${backendUrl}/api/admin/${path[0]}${req.nextUrl.search}`, {
      method,
      headers: { authorization: `Bearer ${process.env.ADMIN_TOKEN ?? ""}` },
      cache: "no-store",
      signal: AbortSignal.timeout(20000),
    });
    const body = await r.text();
    return new NextResponse(body, { status: r.status, headers: { "content-type": "application/json", "cache-control": "no-store" } });
  } catch {
    return NextResponse.json({ error: "backend unavailable" }, { status: 502 });
  }
}

export async function GET(req: NextRequest, { params }: { params: Promise<{ path: string[] }> }) {
  return proxy(req, (await params).path, "GET");
}

export async function POST(req: NextRequest, { params }: { params: Promise<{ path: string[] }> }) {
  return proxy(req, (await params).path, "POST");
}
