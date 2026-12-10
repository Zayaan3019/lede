import type { Metadata } from "next";
import Link from "next/link";
import { notFound, permanentRedirect } from "next/navigation";
import { OutletStack } from "@/components/StoryCards";
import { TimeAgo } from "@/components/TimeAgo";
import { XPostCard } from "@/components/XPost";
import type { Article, StoryDetail } from "@/lib/api";
import { backend } from "@/lib/api";
import { favicon, parseStoryId, sectionLabel, storyPath } from "@/lib/format";

export const revalidate = 30;

async function load(param: string): Promise<StoryDetail | { redirect: number } | null> {
  const id = parseStoryId(param);
  if (!id) return null;
  try {
    return await backend<StoryDetail | { redirect: number }>(`/api/stories/${id}`, 30);
  } catch {
    return null;
  }
}

export async function generateMetadata({ params }: { params: Promise<{ id: string }> }): Promise<Metadata> {
  const data = await load((await params).id);
  if (!data || "redirect" in data) return { title: "Story" };
  return {
    title: data.story.headline,
    description: data.story.summary ?? undefined,
    openGraph: { title: data.story.headline, description: data.story.summary ?? undefined,
      images: data.story.image_url ? [data.story.image_url] : undefined },
  };
}

const METHOD_LABELS: Record<string, string> = {
  seed: "first report of the event",
  embed: "matched by meaning (sentence embeddings)",
  llm: "borderline match confirmed by the AI editor",
  title: "identical wire copy",
  link: "X post linking to a report already here",
};

const EVENT_LABELS: Record<string, string> = {
  created: "First report",
  source_added: "New outlet joined",
  summary_updated: "Summary rewritten",
  merged: "Merged with a parallel story",
};

function Citation({ a, n }: { a: Article; n: number }) {
  return (
    <a
      href={a.url}
      target="_blank"
      rel="noopener noreferrer"
      data-track="click_source"
      data-label="citation"
      title={`${a.source_name}: ${a.title}`}
      className="ml-1 inline-flex translate-y-[-1px] items-center gap-1 rounded-full border border-rule bg-card px-1.5 py-px align-middle text-[11px] font-medium text-ink-2 no-underline hover:border-accent hover:text-accent"
    >
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={favicon(a.domain)} alt="" width={11} height={11} className="h-[11px] w-[11px] rounded-full" />
      {a.source_name.replace(/^The /, "")}
      <span className="sr-only">source {n}</span>
    </a>
  );
}

export default async function StoryPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const data = await load(id);
  if (!data) notFound();
  if ("redirect" in data) permanentRedirect(`/story/${data.redirect}`);
  const { story: s, articles, posts, timeline, related, dedup } = data;

  const byId = new Map(articles.map((a) => [a.id, a]));
  const postIds = new Set(posts.map((p) => p.id));
  const outletsCount = new Set(articles.map((a) => a.source_name)).size;
  const grouped = new Map<string, Article[]>();
  for (const a of [...articles].reverse()) {
    grouped.set(a.source_name, [...(grouped.get(a.source_name) ?? []), a]);
  }

  return (
    <article data-story-page={s.id} className="grid gap-12 py-8 lg:grid-cols-[minmax(0,1fr)_320px]">
      <div className="min-w-0 max-w-[720px]">
        <nav className="kicker flex items-center gap-2 text-ink-3">
          <Link href={s.section ? `/s/${s.section}` : "/"} className="text-accent hover:underline">
            {sectionLabel(s.section)}
          </Link>
          {s.developing && <span className="rounded-sm bg-accent-soft px-1.5 py-0.5 text-[10px] text-accent">Developing</span>}
        </nav>
        <h1 className="headline mt-3 text-[34px] font-semibold leading-[1.1] sm:text-[44px]">{s.headline}</h1>
        <div className="mt-4 flex flex-wrap items-center gap-x-3 gap-y-1.5 text-[13px] text-ink-3">
          <OutletStack outlets={s.outlets} max={6} />
          <span className="text-ink-2">
            {outletsCount} outlet{outletsCount === 1 ? "" : "s"}
            {posts.length > 0 && ` · ${posts.length} X post${posts.length === 1 ? "" : "s"}`}
          </span>
          <span aria-hidden>·</span>
          <TimeAgo iso={s.first_published_at} prefix="first reported " />
          <span aria-hidden>·</span>
          <TimeAgo iso={s.last_item_at} prefix="updated " />
        </div>

        {s.image_url && (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={s.image_url} alt="" referrerPolicy="no-referrer" className="mt-6 aspect-[16/9] w-full rounded-sm bg-chip object-cover" />
        )}

        {s.summary && (
          <p className="prose-lede mt-6 text-[19px] leading-[1.6] text-ink">{s.summary}</p>
        )}
        {s.summary_status !== "llm" && (
          <p className="mt-3 rounded-md bg-chip px-3 py-2 text-[12.5px] text-ink-2">
            The AI summary for this story is queued. Until then you are reading the lead outlet&apos;s own standfirst.
          </p>
        )}

        {s.key_points?.length > 0 && (
          <section className="mt-8">
            <h2 className="kicker border-b border-ink pb-2">Key points</h2>
            <ul className="mt-3 space-y-3">
              {s.key_points.map((p, i) => (
                <li key={i} className="flex gap-3 text-[16px] leading-relaxed">
                  <span className="mt-[11px] h-1.5 w-1.5 shrink-0 rounded-full bg-accent" aria-hidden />
                  <span>
                    {p.text}
                    {p.items.map((itemId) => {
                      const a = byId.get(itemId);
                      if (a) return <Citation key={itemId} a={a} n={itemId} />;
                      if (postIds.has(itemId)) {
                        const post = posts.find((x) => x.id === itemId)!;
                        return (
                          <a key={itemId} href={post.url} target="_blank" rel="noopener noreferrer" data-track="click_x"
                            data-label="citation"
                            className="ml-1 inline-flex translate-y-[-1px] items-center rounded-full border border-rule bg-card px-1.5 py-px align-middle text-[11px] font-medium text-ink-2 hover:border-accent hover:text-accent">
                            𝕏 @{post.handle}
                          </a>
                        );
                      }
                      return null;
                    })}
                  </span>
                </li>
              ))}
            </ul>
          </section>
        )}

        {(s.why_it_matters || s.divergence) && (
          <div className="mt-7 grid gap-3 sm:grid-cols-2">
            {s.why_it_matters && (
              <div className="rounded-md border border-rule bg-card p-4">
                <h3 className="kicker text-ink-3">Why it matters</h3>
                <p className="mt-1.5 text-[14.5px] leading-relaxed">{s.why_it_matters}</p>
              </div>
            )}
            {s.divergence && (
              <div className="rounded-md border border-amber-300/60 bg-amber-50 p-4 dark:border-amber-800/60 dark:bg-amber-950/30">
                <h3 className="kicker text-amber-800 dark:text-amber-300">Where reports differ</h3>
                <p className="mt-1.5 text-[14.5px] leading-relaxed">{s.divergence}</p>
              </div>
            )}
          </div>
        )}

        <section className="mt-10">
          <h2 className="kicker flex items-baseline justify-between border-b border-ink pb-2">
            <span>How it&apos;s being covered</span>
            <span className="font-normal normal-case tracking-normal text-ink-3">{articles.length} reports, newest first</span>
          </h2>
          <ul className="divide-y divide-rule">
            {[...grouped.entries()].map(([outlet, items]) => (
              <li key={outlet} className="py-4">
                <div className="flex items-center gap-2 text-[12.5px] font-semibold text-ink-2">
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img src={favicon(items[0].domain)} alt="" width={16} height={16} className="h-4 w-4 rounded-full" />
                  {outlet}
                </div>
                {items.map((a) => (
                  <a key={a.id} href={a.url} target="_blank" rel="noopener noreferrer" data-track="click_source" data-label="coverage"
                    className="group mt-1.5 block">
                    <span className="headline text-[18px] font-medium leading-snug group-hover:text-accent">{a.title}</span>
                    <span className="ml-1.5 text-[12px] text-ink-3">↗</span>
                    {a.excerpt && <span className="mt-1 line-clamp-2 block text-[14px] text-ink-2">{a.excerpt}</span>}
                    <span className="mt-1 block text-[12px] text-ink-3">
                      {a.domain} · <TimeAgo iso={a.published_at} />
                    </span>
                  </a>
                ))}
              </li>
            ))}
          </ul>
        </section>

        {posts.length > 0 && (
          <section className="mt-10">
            <h2 className="kicker border-b border-ink pb-2">On 𝕏</h2>
            <div className="mt-4 grid gap-3">
              {posts
                .slice()
                .sort((a, b) => (b.likes ?? 0) - (a.likes ?? 0))
                .map((p) => (
                  <XPostCard key={p.id} p={p} storyId={s.id} />
                ))}
            </div>
          </section>
        )}
      </div>

      <aside className="space-y-8 lg:sticky lg:top-[110px] lg:self-start">
        <section className="rounded-md border border-rule bg-card p-4">
          <h2 className="kicker text-ink-3">How this story was assembled</h2>
          <p className="mt-2 text-[13.5px] leading-relaxed text-ink-2">
            {s.n_items} reports were recognised as the same event and merged here:
          </p>
          <ul className="tabular mt-2 space-y-1 text-[13px]">
            {Object.entries(dedup)
              .sort((a, b) => b[1] - a[1])
              .map(([m, n]) => (
                <li key={m} className="flex justify-between gap-3">
                  <span className="text-ink-2">{METHOD_LABELS[m] ?? m}</span>
                  <span className="font-semibold">{n}</span>
                </li>
              ))}
          </ul>
          {s.summary_status === "llm" && s.summarized_at && (
            <p className="mt-3 border-t border-rule pt-3 text-[12.5px] leading-relaxed text-ink-3">
              Summary written from these reports only, <TimeAgo iso={s.summarized_at} />. Every key point links to the
              reports that support it.
            </p>
          )}
        </section>

        {timeline.length > 0 && (
          <section>
            <h2 className="kicker border-b border-ink pb-2">Timeline</h2>
            <ol className="relative mt-3 space-y-3 border-l border-rule pl-4">
              {timeline.slice(-12).map((e, i) => (
                <li key={i} className="text-[13px]">
                  <span className="absolute -left-[4.5px] mt-1.5 h-2 w-2 rounded-full bg-rule-2" aria-hidden />
                  <div className="text-ink-3">
                    <TimeAgo iso={e.ts} />
                  </div>
                  <div className="font-medium">{EVENT_LABELS[e.kind] ?? e.kind}</div>
                  {typeof e.detail?.source === "string" && <div className="text-ink-2">{e.detail.source as string}</div>}
                </li>
              ))}
            </ol>
          </section>
        )}

        {related.length > 0 && (
          <section>
            <h2 className="kicker border-b border-ink pb-2">Related</h2>
            <ul className="divide-y divide-rule">
              {related.map((r) => (
                <li key={r.id} className="py-3">
                  <Link href={storyPath(r.id, r.headline)} data-track="click_story" data-story={r.id} data-section="related"
                    className="headline text-[15.5px] font-medium leading-snug hover:text-accent">
                    {r.headline}
                  </Link>
                  <div className="mt-1 text-[12px] text-ink-3">
                    {sectionLabel(r.section)} · {r.n_sources} outlet{r.n_sources === 1 ? "" : "s"}
                  </div>
                </li>
              ))}
            </ul>
          </section>
        )}
      </aside>
    </article>
  );
}
