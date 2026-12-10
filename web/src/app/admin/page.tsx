import type { Metadata } from "next";
import { Dashboard } from "@/components/admin/Dashboard";
import { isAdmin } from "@/lib/adminAuth";

export const metadata: Metadata = { title: "Operator dashboard", robots: { index: false, follow: false } };
export const dynamic = "force-dynamic";

export default async function AdminPage({ searchParams }: { searchParams: Promise<{ error?: string }> }) {
  if (await isAdmin()) return <Dashboard />;
  const error = (await searchParams).error;
  return (
    <div className="mx-auto max-w-sm py-24">
      <p className="kicker text-accent">Operators only</p>
      <h1 className="headline mt-2 text-3xl font-semibold">Lede dashboard</h1>
      <p className="mt-2 text-[14px] text-ink-2">Usage analytics and pipeline health. Sign in with the operator password.</p>
      <form action="/api/admin/login" method="post" className="mt-6 space-y-3">
        <input
          type="password"
          name="password"
          required
          autoFocus
          placeholder="Password"
          aria-label="Password"
          className="h-11 w-full rounded-md border border-rule-2 bg-card px-3 text-[15px] focus:border-ink focus:outline-none"
        />
        {error && <p className="text-[13px] text-accent">That password did not match.</p>}
        <button className="h-11 w-full rounded-md bg-ink text-[14px] font-medium text-paper">Sign in</button>
      </form>
    </div>
  );
}
