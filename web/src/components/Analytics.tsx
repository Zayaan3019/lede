"use client";

import { usePathname } from "next/navigation";
import { useEffect, useRef } from "react";
import { currentStoryId, flush, track } from "@/lib/analytics";

const HEARTBEAT_S = 15;
const ACTIVE_WINDOW_MS = 30_000;

/** Mounted once in the root layout. Records page views, engaged time
 *  (heartbeats only while the tab is visible and the reader was active in the
 *  last 30 s), scroll depth on story pages, story-card impressions and every
 *  tracked click (story cards, outbound source links, X posts). */
export function Analytics() {
  const path = usePathname();
  const lastActive = useRef(Date.now());
  const view = useRef<{ start: number; maxScroll: number; milestones: Set<number>; story: number | null } | null>(null);
  const seen = useRef<Set<number>>(new Set());
  const pendingImpressions = useRef<number[]>([]);

  // Global listeners: activity, clicks, flush timers, tab hide.
  useEffect(() => {
    const active = () => (lastActive.current = Date.now());
    const onClick = (e: MouseEvent) => {
      active();
      const a = (e.target as HTMLElement | null)?.closest<HTMLElement>("[data-track]");
      if (!a) return;
      const type = a.dataset.track!;
      const story = a.dataset.story ? Number(a.dataset.story) : currentStoryId();
      const props: Record<string, unknown> = {};
      if (a.dataset.pos) props.position = Number(a.dataset.pos);
      if (a.dataset.section) props.section = a.dataset.section;
      if (a.dataset.label) props.label = a.dataset.label;
      track(type, { story_id: story, target: (a as HTMLAnchorElement).href || undefined, props });
      if (type === "click_source" || type === "click_x") flush(true);
    };
    const onHide = () => {
      if (document.visibilityState === "hidden") {
        leave();
        flush(true);
      }
    };
    const beat = setInterval(() => {
      if (document.visibilityState === "visible" && Date.now() - lastActive.current < ACTIVE_WINDOW_MS) {
        track("heartbeat", { value: HEARTBEAT_S, story_id: view.current?.story ?? null });
      }
    }, HEARTBEAT_S * 1000);
    const flusher = setInterval(() => {
      if (pendingImpressions.current.length) {
        track("impression", { props: { ids: pendingImpressions.current.splice(0) } });
      }
      flush();
    }, 5000);
    const onPageHide = () => {
      leave();
      flush(true);
    };
    for (const ev of ["scroll", "mousemove", "keydown", "touchstart"]) {
      window.addEventListener(ev, active, { passive: true });
    }
    document.addEventListener("click", onClick, true);
    document.addEventListener("visibilitychange", onHide);
    window.addEventListener("pagehide", onPageHide);
    return () => {
      for (const ev of ["scroll", "mousemove", "keydown", "touchstart"]) window.removeEventListener(ev, active);
      document.removeEventListener("click", onClick, true);
      document.removeEventListener("visibilitychange", onHide);
      window.removeEventListener("pagehide", onPageHide);
      clearInterval(beat);
      clearInterval(flusher);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function leave() {
    const v = view.current;
    if (!v) return;
    track("page_leave", {
      story_id: v.story,
      value: Date.now() - v.start,
      props: v.story ? { scroll: Math.round(v.maxScroll) } : {},
    });
    view.current = null;
  }

  // Per page view: pageview, section, scroll depth, impressions.
  useEffect(() => {
    leave();
    // Wait a tick so the new page's DOM (and data-story-page) is in place.
    const t = setTimeout(() => {
      const story = currentStoryId();
      view.current = { start: Date.now(), maxScroll: 0, milestones: new Set(), story };
      track("pageview", { story_id: story, props: { title: document.title.slice(0, 140) } });
      if (path === "/" || path.startsWith("/s/")) {
        track("section", { props: { section: path === "/" ? "top" : path.split("/")[2] } });
      }
      seen.current = new Set();
      observe();
    }, 50);

    const onScroll = () => {
      const v = view.current;
      if (!v || !v.story) return;
      const article = document.querySelector<HTMLElement>("[data-story-page]");
      if (!article) return;
      const rect = article.getBoundingClientRect();
      const read = Math.min(100, Math.max(0, ((window.innerHeight - rect.top) / rect.height) * 100));
      v.maxScroll = Math.max(v.maxScroll, read);
      for (const m of [25, 50, 75, 100]) {
        if (v.maxScroll >= m - 0.5 && !v.milestones.has(m)) {
          v.milestones.add(m);
          track("scroll", { story_id: v.story, value: m });
        }
      }
    };
    window.addEventListener("scroll", onScroll, { passive: true });

    let io: IntersectionObserver | null = null;
    let mo: MutationObserver | null = null;
    function observe() {
      io?.disconnect();
      io = new IntersectionObserver(
        (entries) => {
          for (const e of entries) {
            if (!e.isIntersecting) continue;
            const id = Number((e.target as HTMLElement).dataset.impression);
            if (id && !seen.current.has(id)) {
              seen.current.add(id);
              pendingImpressions.current.push(id);
            }
            io?.unobserve(e.target);
          }
        },
        { threshold: 0.6 },
      );
      document.querySelectorAll("[data-impression]").forEach((el) => io!.observe(el));
      mo?.disconnect();
      mo = new MutationObserver(() => document.querySelectorAll("[data-impression]").forEach((el) => io!.observe(el)));
      mo.observe(document.getElementById("main") ?? document.body, { childList: true, subtree: true });
    }

    return () => {
      clearTimeout(t);
      window.removeEventListener("scroll", onScroll);
      io?.disconnect();
      mo?.disconnect();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path]);

  return null;
}
