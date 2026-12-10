import Link from "next/link";
import type { Status, StoryCard, XPost } from "@/lib/api";
import { safeBackend } from "@/lib/api";
import { compact, sectionLabel, storyPath } from "@/lib/format";
import { LeadStory, StoryRow, StoryTile } from "./StoryCards";
import { XPostCard } from "./XPost";

function PipelineBox({ status }: { status: Status | null }) {
  if (!status) return null;
  const run = status.last_run?.stats;
  return (
    <section className="rounded-md border border-rule bg-card p-4">
      <h2 className="kicker text-ink-3">How this page was made</h2>
      <p className="mt-2 text-[14px] leading-relaxed text-ink-2">
        In the last 48 hours Lede read{" "}
        <strong className="tabular text-ink">{compact(status.counts.reports)}</strong> reports and X posts and merged them into{" "}
        <strong className="tabular text-ink">{compact(status.counts.stories)}</strong> stories;{" "}
        <strong className="tabular text-ink">{compact(status.counts.multi)}</strong> of those combine two or more outlets.
      </p>
      <dl className="tabular mt-3 grid grid-cols-2 gap-2 text-[12px]">
        <div className="rounded bg-chip px-2.5 py-2">
          <dt className="text-ink-3">Sources</dt>
          <dd className="font-semibold">{status.sources.feeds} feeds · {status.sources.x_accounts} on 𝕏</dd>
        </div>
        <div className="rounded bg-chip px-2.5 py-2">
          <dt className="text-ink-3">Checked every</dt>
          <dd className="font-semibold">{Math.round(status.cycle_seconds / 60)} minutes</dd>
        </div>
        {run?.ingest && (
          <div className="col-span-2 rounded bg-chip px-2.5 py-2">
            <dt className="text-ink-3">Last cycle</dt>
            <dd className="font-semibold">
              {run.ingest.new_items} new reports → {run.cluster?.new_stories ?? 0} new stories,{" "}
              {(run.cluster?.processed ?? 0) - (run.cluster?.new_stories ?? 0)} merged into existing
            </dd>
          </div>
        )}
      </dl>
      <Link href="/about" className="mt-3 inline-block text-[13px] font-medium text-accent hover:underline">
        How Lede works →
      </Link>
    </section>
  );
}

function MostCovered({ stories }: { stories: StoryCard[] }) {
  const top = [...stories].sort((a, b) => b.n_sources - a.n_sources).filter((s) => s.n_sources > 1).slice(0, 5);
  if (!top.length) return null;
  return (
    <section>
      <h2 className="kicker border-b border-ink pb-2 text-ink">Most covered</h2>
      <ol className="divide-y divide-rule">
        {top.map((s, i) => (
          <li key={s.id} className="flex gap-3 py-3">
            <span className="headline w-5 shrink-0 text-[22px] font-semibold leading-none text-accent">{i + 1}</span>
            <div>
              <Link href={storyPath(s.id, s.headline)} data-track="click_story" data-story={s.id} data-section="most-covered"
                data-pos={i} className="headline text-[15.5px] font-medium leading-snug hover:text-accent">
                {s.headline}
              </Link>
              <div className="tabular mt-1 text-[12px] text-ink-3">{s.n_sources} outlets{s.n_x ? ` · 𝕏 ${s.n_x}` : ""}</div>
            </div>
          </li>
        ))}
      </ol>
    </section>
  );
}

export async function Feed({ section }: { section: string }) {
  const [feed, posts, status] = await Promise.all([
    safeBackend<{ stories: StoryCard[] }>(`/api/feed?section=${section}&limit=40`, { stories: [] }, 30),
    safeBackend<{ posts: XPost[] }>(`/api/x/live?limit=6`, { posts: [] }, 60),
    safeBackend<Status | null>(`/api/status`, null, 30),
  ]);
  const stories = feed.stories;
  if (!stories.length) {
    return (
      <div className="py-24 text-center text-ink-2">
        <p className="headline text-2xl">No stories here yet.</p>
        <p className="mt-2 text-[14px]">The next ingestion cycle runs within five minutes.</p>
      </div>
    );
  }
  const [lead, ...rest] = stories;
  const tiles = rest.slice(0, 4);
  const rows = rest.slice(4);
  return (
    <div className="grid gap-10 py-7 lg:grid-cols-[minmax(0,1fr)_340px]">
      <div>
        {section !== "top" && (
          <h1 className="headline mb-5 text-[34px] font-semibold">
            {section === "latest" ? "Latest" : sectionLabel(section)}
          </h1>
        )}
        <LeadStory s={lead} pos={0} section={section} />
        {tiles.length > 0 && (
          <div className="grid gap-x-7 gap-y-8 border-b border-rule py-7 sm:grid-cols-2">
            {tiles.map((s, i) => (
              <StoryTile key={s.id} s={s} pos={i + 1} section={section} />
            ))}
          </div>
        )}
        <div>
          {rows.map((s, i) => (
            <StoryRow key={s.id} s={s} pos={i + 5} section={section} />
          ))}
        </div>
      </div>
      <aside className="space-y-8 lg:sticky lg:top-[110px] lg:max-h-[calc(100vh-120px)] lg:self-start lg:overflow-y-auto lg:pb-6 no-scrollbar">
        <PipelineBox status={status} />
        {section === "top" && <MostCovered stories={stories} />}
        {posts.posts.length > 0 && (
          <section>
            <h2 className="kicker flex items-center gap-2 border-b border-ink pb-2 text-ink">
              <span>On 𝕏 now</span>
              <span className="font-normal normal-case tracking-normal text-ink-3">newsroom posts, by engagement</span>
            </h2>
            <div className="mt-3 space-y-3">
              {posts.posts.map((p) => (
                <XPostCard key={p.id} p={p} compactView />
              ))}
            </div>
          </section>
        )}
      </aside>
    </div>
  );
}
