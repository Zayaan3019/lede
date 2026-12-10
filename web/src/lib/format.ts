export const SECTIONS: { slug: string; label: string }[] = [
  { slug: "top", label: "Top" },
  { slug: "latest", label: "Latest" },
  { slug: "world", label: "World" },
  { slug: "india", label: "India" },
  { slug: "business", label: "Business" },
  { slug: "tech", label: "Tech" },
  { slug: "science", label: "Science" },
  { slug: "sports", label: "Sports" },
  { slug: "entertainment", label: "Culture" },
];

export const sectionLabel = (slug: string) =>
  SECTIONS.find((s) => s.slug === slug)?.label ?? slug.charAt(0).toUpperCase() + slug.slice(1);

export function timeAgo(iso: string | null | undefined, now: number = Date.now()): string {
  if (!iso) return "";
  const s = Math.max(0, Math.round((now - new Date(iso).getTime()) / 1000));
  if (s < 60) return "just now";
  const m = Math.round(s / 60);
  if (m < 60) return `${m} min ago`;
  const h = Math.round(m / 60);
  if (h < 24) return `${h} hr ago`;
  const d = Math.round(h / 24);
  return `${d} day${d > 1 ? "s" : ""} ago`;
}

export function clock(iso: string): string {
  return new Date(iso).toLocaleString("en-GB", {
    day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "Asia/Kolkata",
  }) + " IST";
}

export function compact(n: number | null | undefined): string {
  const v = Number(n ?? 0);
  if (v >= 1_000_000) return `${(v / 1_000_000).toFixed(v >= 10_000_000 ? 0 : 1)}M`;
  if (v >= 1_000) return `${(v / 1_000).toFixed(v >= 10_000 ? 0 : 1)}K`;
  return String(Math.round(v));
}

export const favicon = (domain: string) =>
  `https://www.google.com/s2/favicons?domain=${encodeURIComponent(domain)}&sz=64`;

export function storyPath(id: number, headline: string): string {
  const slug = headline
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "")
    .slice(0, 70)
    .replace(/-[^-]*$/, "");
  return `/story/${id}${slug ? `-${slug}` : ""}`;
}

export function parseStoryId(param: string): number | null {
  const m = /^(\d+)/.exec(param);
  return m ? Number(m[1]) : null;
}
