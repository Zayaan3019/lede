"use client";

import { useEffect } from "react";
import { track } from "@/lib/analytics";

export function SearchTracker({ q, results }: { q: string; results: number }) {
  useEffect(() => {
    track("search", { value: results, props: { q, results } });
  }, [q, results]);
  return null;
}
