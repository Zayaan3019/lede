// Server-side access to the Lede backend. Only server components and route
// handlers import this: BACKEND_URL and the admin token never reach the browser.
import "server-only";

export type Outlet = { name: string; domain: string; weight: number };

export type StoryCard = {
  id: number;
  headline: string;
  summary: string | null;
  section: string;
  n_sources: number;
  n_articles: number;
  n_x: number;
  x_engagement: number;
  image_url: string | null;
  first_published_at: string | null;
  last_item_at: string;
  summary_status: "pending" | "llm" | "extractive";
  tags: string[];
  score: number;
  developing: boolean;
  outlets: Outlet[];
};

export type KeyPoint = { text: string; items: number[] };

export type Article = {
  id: number;
  url: string;
  title: string;
  published_at: string;
  source_name: string;
  domain: string;
  cluster_method: string | null;
  excerpt: string;
};

export type XPost = {
  id: number;
  url: string;
  text: string;
  published_at: string;
  source_name: string;
  image_url: string | null;
  handle?: string;
  name?: string;
  avatar?: string;
  likes?: number;
  reposts?: number;
  replies?: number;
  views?: number;
  via?: string;
  story_id?: number;
  story_headline?: string;
};

export type StoryDetail = {
  story: StoryCard & {
    key_points: KeyPoint[];
    why_it_matters: string | null;
    divergence: string | null;
    summary_model: string | null;
    summarized_at: string | null;
    n_items: number;
    first_seen_at: string;
  };
  articles: Article[];
  posts: XPost[];
  timeline: { ts: string; kind: string; detail: Record<string, unknown> }[];
  related: { id: number; headline: string; section: string; n_sources: number; last_item_at: string }[];
  dedup: Record<string, number>;
};

export type Status = {
  last_run: {
    started_at: string;
    finished_at: string;
    status: string;
    stats: { ingest?: { new_items: number }; cluster?: { new_stories: number; processed: number } };
  } | null;
  cycle_seconds: number;
  counts: { stories: number; reports: number; multi: number };
  sources: { feeds: number; x_accounts: number; healthy: number };
  now: string;
};

const BACKEND = process.env.BACKEND_URL ?? "http://localhost:8000";

export async function backend<T>(path: string, revalidate = 30, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BACKEND}${path}`, {
    ...init,
    next: revalidate > 0 ? { revalidate } : undefined,
    cache: revalidate > 0 ? undefined : "no-store",
    signal: AbortSignal.timeout(12000),
  });
  if (!res.ok) throw new Error(`backend ${path} -> ${res.status}`);
  return res.json() as Promise<T>;
}

export async function safeBackend<T>(path: string, fallback: T, revalidate = 30): Promise<T> {
  try {
    return await backend<T>(path, revalidate);
  } catch (err) {
    console.error(err);
    return fallback;
  }
}

export const backendUrl = BACKEND;
