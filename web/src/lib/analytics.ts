// First-party, cookie-less analytics client.
//
// visitor id: random, kept in localStorage (no cookies, no fingerprinting)
// session id: rolls over after 30 idle minutes
// Events are queued and flushed every 5 s, and with sendBeacon when the tab is
// hidden or closed, so outbound clicks and final read time are not lost.

type EventIn = {
  story_id?: number | null;
  target?: string;
  value?: number;
  props?: Record<string, unknown>;
};

type QueuedEvent = EventIn & { type: string; path: string };

const VISITOR_KEY = "lede-vid";
const SESSION_KEY = "lede-sid";
const SESSION_IDLE_MS = 30 * 60 * 1000;

const queue: QueuedEvent[] = [];
let visitorId = "";
let isNew = false;
let context: Record<string, string> | null = null;

function rid(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) return crypto.randomUUID().replace(/-/g, "");
  return Math.random().toString(36).slice(2) + Date.now().toString(36);
}

function ensureIds(): { visitor: string; session: string } {
  if (!visitorId) {
    try {
      const v = localStorage.getItem(VISITOR_KEY);
      if (v) visitorId = v;
      else {
        visitorId = rid();
        isNew = true;
        localStorage.setItem(VISITOR_KEY, visitorId);
      }
    } catch {
      visitorId = visitorId || rid();
    }
  }
  let session = "";
  try {
    const raw = localStorage.getItem(SESSION_KEY);
    const now = Date.now();
    const parsed = raw ? (JSON.parse(raw) as { id: string; last: number }) : null;
    session = parsed && now - parsed.last < SESSION_IDLE_MS ? parsed.id : rid();
    localStorage.setItem(SESSION_KEY, JSON.stringify({ id: session, last: now }));
  } catch {
    session = session || rid();
  }
  return { visitor: visitorId, session };
}

function captureContext(): Record<string, string> {
  if (context) return context;
  const params = new URLSearchParams(location.search);
  context = {
    referrer: document.referrer || "",
    utm_source: params.get("utm_source") || params.get("ref") || "",
    utm_medium: params.get("utm_medium") || "",
    utm_campaign: params.get("utm_campaign") || "",
  };
  return context;
}

export function currentStoryId(): number | null {
  if (typeof document === "undefined") return null;
  const el = document.querySelector<HTMLElement>("[data-story-page]");
  return el ? Number(el.dataset.storyPage) : null;
}

export function track(type: string, ev: EventIn = {}): void {
  if (typeof window === "undefined") return;
  if (navigator.webdriver) return; // automated browsers are not readers
  if (location.pathname.startsWith("/admin")) return; // operators are not readers
  queue.push({ type, path: location.pathname, story_id: ev.story_id ?? currentStoryId(), ...ev });
  if (queue.length >= 40) flush();
}

export function flush(useBeacon = false): void {
  if (!queue.length || typeof window === "undefined") return;
  const { visitor, session } = ensureIds();
  const payload = JSON.stringify({
    visitor_id: visitor,
    session_id: session,
    is_new: isNew,
    context: captureContext(),
    events: queue.splice(0, queue.length),
  });
  if (useBeacon && navigator.sendBeacon) {
    navigator.sendBeacon("/api/e", new Blob([payload], { type: "application/json" }));
  } else {
    fetch("/api/e", { method: "POST", body: payload, keepalive: true, headers: { "content-type": "application/json" } }).catch(() => {});
  }
}
