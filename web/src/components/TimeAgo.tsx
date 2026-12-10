"use client";

import { useEffect, useState } from "react";
import { clock, timeAgo } from "@/lib/format";

/** Relative time that stays correct on a page left open, without a hydration
 *  mismatch: the server renders the absolute time, the client swaps in "x min ago". */
export function TimeAgo({ iso, prefix = "" }: { iso: string | null | undefined; prefix?: string }) {
  const [now, setNow] = useState<number | null>(null);
  useEffect(() => {
    setNow(Date.now());
    const t = setInterval(() => setNow(Date.now()), 30_000);
    return () => clearInterval(t);
  }, []);
  if (!iso) return null;
  return (
    <time dateTime={iso} title={clock(iso)} className="tabular">
      {prefix}
      {now === null ? clock(iso) : timeAgo(iso, now)}
    </time>
  );
}
