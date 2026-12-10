"use client";

import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { track } from "@/lib/analytics";
import { compact, timeAgo } from "@/lib/format";

type Status = {
  last_run: { finished_at: string; status: string } | null;
  cycle_seconds: number;
  counts: { stories: number; reports: number; multi: number };
  sources: { feeds: number; x_accounts: number; healthy: number };
};

/** "Live · updated 3 min ago". Polls the pipeline status every minute; when a
 *  newer ingestion cycle has finished since the page loaded, offers a one-tap
 *  refresh instead of reshuffling the page under the reader. */
export function LiveStatus() {
  const router = useRouter();
  const [status, setStatus] = useState<Status | null>(null);
  const [now, setNow] = useState(() => Date.now());
  const [fresh, setFresh] = useState(false);
  const first = useRef<string | null>(null);

  useEffect(() => {
    let stop = false;
    const load = async () => {
      try {
        const r = await fetch("/api/status", { cache: "no-store" });
        if (!r.ok) return;
        const s: Status = await r.json();
        if (stop) return;
        setStatus(s);
        const at = s.last_run?.finished_at ?? null;
        if (first.current === null) first.current = at;
        else if (at && at !== first.current) setFresh(true);
      } catch {}
    };
    load();
    const poll = setInterval(load, 60_000);
    const tick = setInterval(() => setNow(Date.now()), 20_000);
    return () => {
      stop = true;
      clearInterval(poll);
      clearInterval(tick);
    };
  }, []);

  if (!status?.last_run) {
    return <span className="text-[12px] text-ink-3">Connecting…</span>;
  }
  const age = (now - new Date(status.last_run.finished_at).getTime()) / 1000;
  const stale = age > 20 * 60;
  return (
    <>
      <span
        className="flex items-center gap-1.5 text-[12px] text-ink-2"
        title={`${status.sources.feeds} RSS feeds and ${status.sources.x_accounts} X accounts, checked every ${Math.round(
          status.cycle_seconds / 60,
        )} minutes`}
      >
        <span className={`h-2 w-2 rounded-full ${stale ? "bg-amber-500" : "live-dot bg-live"}`} aria-hidden />
        <span className="font-medium text-ink">{stale ? "Delayed" : "Live"}</span>
        <span className="hidden sm:inline">· updated {timeAgo(status.last_run.finished_at, now)}</span>
        <span className="hidden text-ink-3 2xl:inline">
          · {compact(status.counts.stories)} stories from {compact(status.counts.reports)} reports
        </span>
      </span>
      {fresh && (
        <button
          onClick={() => {
            track("refresh_click");
            setFresh(false);
            first.current = status.last_run?.finished_at ?? null;
            router.refresh();
          }}
          className="slide-down fixed left-1/2 top-[100px] z-40 rounded-full bg-ink px-4 py-2 text-[13px] font-medium text-paper shadow-lg"
        >
          ↑ New updates · Refresh
        </button>
      )}
    </>
  );
}
