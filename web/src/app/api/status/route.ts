import { NextResponse } from "next/server";
import { backend } from "@/lib/api";

export const dynamic = "force-dynamic";

export async function GET() {
  try {
    const data = await backend("/api/status", 0);
    return NextResponse.json(data, { headers: { "cache-control": "public, s-maxage=20, stale-while-revalidate=40" } });
  } catch {
    return NextResponse.json({ error: "backend unavailable" }, { status: 503 });
  }
}
