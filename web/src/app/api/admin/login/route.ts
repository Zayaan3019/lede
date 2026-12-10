import { NextRequest, NextResponse } from "next/server";
import { ADMIN_COOKIE, checkPassword, sessionToken } from "@/lib/adminAuth";

const COOKIE_OPTS = { httpOnly: true, sameSite: "lax" as const, secure: process.env.NODE_ENV === "production", path: "/", maxAge: 60 * 60 * 24 * 14 };

// Form login: POST password=...
export async function POST(req: NextRequest) {
  const form = await req.formData();
  const ok = await checkPassword(String(form.get("password") ?? ""));
  const res = NextResponse.redirect(new URL(ok ? "/admin" : "/admin?error=1", req.url), 303);
  if (ok) res.cookies.set(ADMIN_COOKIE, (await sessionToken())!, COOKIE_OPTS);
  return res;
}

// Access link: GET /api/admin/login?key=... sets the session and lands on /admin.
export async function GET(req: NextRequest) {
  const ok = await checkPassword(req.nextUrl.searchParams.get("key") ?? "");
  const res = NextResponse.redirect(new URL(ok ? "/admin" : "/admin?error=1", req.url), 303);
  if (ok) res.cookies.set(ADMIN_COOKIE, (await sessionToken())!, COOKIE_OPTS);
  return res;
}
