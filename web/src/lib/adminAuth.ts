// Admin session: an httpOnly cookie holding HMAC(ADMIN_PASSWORD, label).
// Nothing secret reaches the browser; rotating ADMIN_PASSWORD revokes every session.
import "server-only";
import { cookies } from "next/headers";

export const ADMIN_COOKIE = "lede_admin";

async function hmac(secret: string, msg: string): Promise<string> {
  const key = await crypto.subtle.importKey("raw", new TextEncoder().encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const sig = await crypto.subtle.sign("HMAC", key, new TextEncoder().encode(msg));
  return Buffer.from(sig).toString("hex");
}

function safeEqual(a: string, b: string): boolean {
  if (a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

export async function sessionToken(): Promise<string | null> {
  const pw = process.env.ADMIN_PASSWORD;
  return pw ? hmac(pw, "lede-admin-session-v1") : null;
}

export async function checkPassword(candidate: string): Promise<boolean> {
  const pw = process.env.ADMIN_PASSWORD;
  return !!pw && !!candidate && safeEqual(await hmac("cmp", candidate), await hmac("cmp", pw));
}

export async function isAdmin(): Promise<boolean> {
  const expected = await sessionToken();
  const got = (await cookies()).get(ADMIN_COOKIE)?.value;
  return !!expected && !!got && safeEqual(expected, got);
}
