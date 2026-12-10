import type { Metadata } from "next";
import { SearchTracker } from "@/components/SearchTracker";
import { StoryRow } from "@/components/StoryCards";
import type { StoryCard } from "@/lib/api";
import { safeBackend } from "@/lib/api";

export const metadata: Metadata = { title: "Search" };

export default async function SearchPage({ searchParams }: { searchParams: Promise<{ q?: string }> }) {
  const q = ((await searchParams).q ?? "").trim().slice(0, 120);
  const res = q.length >= 2
    ? await safeBackend<{ stories: StoryCard[] }>(`/api/search?q=${encodeURIComponent(q)}`, { stories: [] }, 60)
    : { stories: [] };
  return (
    <div className="mx-auto max-w-[760px] py-8">
      <form action="/search" role="search" className="flex gap-2">
        <input
          name="q"
          defaultValue={q}
          autoFocus={!q}
          placeholder="Search the last two weeks of stories"
          aria-label="Search stories"
          className="h-11 flex-1 rounded-md border border-rule-2 bg-card px-4 text-[16px] focus:border-ink focus:outline-none"
        />
        <button className="h-11 rounded-md bg-ink px-5 text-[14px] font-medium text-paper">Search</button>
      </form>
      {q && (
        <>
          <SearchTracker q={q} results={res.stories.length} />
          <p className="mt-6 text-[13px] text-ink-3">
            {res.stories.length ? `${res.stories.length} stories for “${q}”` : `No stories match “${q}” yet.`}
          </p>
          <div className="mt-2">
            {res.stories.map((s, i) => (
              <StoryRow key={s.id} s={s} pos={i} section="search" />
            ))}
          </div>
        </>
      )}
    </div>
  );
}
