import type { Metadata } from "next";
import { TimeAgo } from "@/components/TimeAgo";
import { safeBackend } from "@/lib/api";
import { favicon } from "@/lib/format";

export const metadata: Metadata = { title: "How Lede works" };
export const revalidate = 120;

type Src = { id: string; kind: string; name: string; handle: string | null; url: string; domain: string; section: string; last_ok_at: string | null; last_strategy: string | null };

const STEPS = [
  {
    n: "1",
    title: "Read",
    body: "Every five minutes Lede polls 27 newsroom RSS feeds and half of its 26 X accounts (each account every ten minutes). Feeds are fetched with conditional GET, so an unchanged feed costs a 304 and nothing else. X is read without the paid API, through two public routes: FxTwitter's open API and the JSON behind X's own embeddable timelines. If one route fails for an account, the other is tried automatically.",
  },
  {
    n: "2",
    title: "Recognise the same event",
    body: "Each new report goes through a cascade: an X post linking to an article already in a story joins it; a syndicated wire copy with the same headline joins it; otherwise the report is embedded locally (bge-small-en-v1.5) and compared with every live story. Clear matches join, clear misses start a new story, and the uncertain middle band goes to an AI editor that is asked one question: is this the same specific event, or just the same topic?",
  },
  {
    n: "3",
    title: "Summarise from the reports only",
    body: "Once a story has its reports, a language model writes a headline, a short summary and key points using only those reports, and must cite which reports back each point. Citations that do not exist are thrown away, and so is any point left without one. When outlets disagree on a figure, the summary says so instead of choosing.",
  },
  {
    n: "4",
    title: "Rank and keep it current",
    body: "Stories are ranked by how many independent outlets carry them (weighted by trust), engagement on X, how fast new outlets are joining, and age. When a new outlet joins a story, its summary is rewritten on a later cycle, and the story timeline records every change.",
  },
];

export default async function About() {
  const { sources } = await safeBackend<{ sources: Src[] }>("/api/sources", { sources: [] }, 120);
  const rss = sources.filter((s) => s.kind === "rss");
  const x = sources.filter((s) => s.kind === "x");
  return (
    <div className="mx-auto max-w-[780px] py-10">
      <p className="kicker text-accent">How it works</p>
      <h1 className="headline mt-2 text-[40px] font-semibold leading-tight">One story per event, with every source a click away.</h1>
      <p className="prose-lede mt-4 text-[18px] leading-relaxed text-ink-2">
        A big event gets reported dozens of times: wire copy, each newsroom&apos;s own version, live posts on X. Lede
        folds all of that into a single story, writes a short brief from those reports only, and shows you exactly who
        reported what, so you can read the original whenever you want more.
      </p>

      <ol className="mt-10 space-y-8">
        {STEPS.map((s) => (
          <li key={s.n} className="grid grid-cols-[44px_1fr] gap-4">
            <span className="headline grid h-11 w-11 place-items-center rounded-full border border-rule-2 text-[20px] font-semibold text-accent">{s.n}</span>
            <div>
              <h2 className="headline text-[22px] font-semibold">{s.title}</h2>
              <p className="mt-1.5 text-[15.5px] leading-relaxed text-ink-2">{s.body}</p>
            </div>
          </li>
        ))}
      </ol>

      <section className="mt-12 rounded-lg border border-rule bg-card p-5">
        <h2 className="headline text-[20px] font-semibold">What Lede will not do</h2>
        <ul className="mt-2 list-disc space-y-1.5 pl-5 text-[15px] leading-relaxed text-ink-2">
          <li>Add facts that are not in the reports, or editorialise.</li>
          <li>Hide where a claim came from: every key point links to its reports.</li>
          <li>Merge two different events of the same kind, such as two earthquakes or two earnings reports. When unsure, it keeps them apart.</li>
          <li>Reproduce articles. You get the publisher&apos;s headline and a short excerpt; the rest is one click away on their site.</li>
        </ul>
      </section>

      <section id="sources" className="mt-12 scroll-mt-28">
        <h2 className="headline text-[26px] font-semibold">Sources</h2>
        <p className="mt-1 text-[14px] text-ink-3">Live status: when each was last read successfully.</p>
        <div className="mt-5 grid gap-8 sm:grid-cols-2">
          <div>
            <h3 className="kicker border-b border-ink pb-2">Newsroom feeds ({rss.length})</h3>
            <ul className="mt-2 divide-y divide-rule text-[14px]">
              {rss.map((s) => (
                <li key={s.id} className="flex items-center gap-2 py-2">
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img src={favicon(s.domain)} alt="" width={16} height={16} className="h-4 w-4 rounded-full" />
                  <span className="truncate">{s.name}</span>
                  <span className="text-[12px] text-ink-3">{s.section}</span>
                  <span className="ml-auto shrink-0 text-[12px] text-ink-3">{s.last_ok_at ? <TimeAgo iso={s.last_ok_at} /> : "pending"}</span>
                </li>
              ))}
            </ul>
          </div>
          <div>
            <h3 className="kicker border-b border-ink pb-2">On 𝕏 ({x.length})</h3>
            <ul className="mt-2 divide-y divide-rule text-[14px]">
              {x.map((s) => (
                <li key={s.id} className="flex items-center gap-2 py-2">
                  <a href={s.url} target="_blank" rel="noopener noreferrer" className="truncate hover:text-accent">@{s.handle}</a>
                  <span className="truncate text-[12px] text-ink-3">{s.name}</span>
                  <span className="ml-auto shrink-0 text-[12px] text-ink-3">{s.last_ok_at ? <TimeAgo iso={s.last_ok_at} /> : "pending"}</span>
                </li>
              ))}
            </ul>
          </div>
        </div>
      </section>

      <section id="privacy" className="mt-12 scroll-mt-28">
        <h2 className="headline text-[26px] font-semibold">Privacy</h2>
        <p className="mt-2 text-[15.5px] leading-relaxed text-ink-2">
          Lede has no accounts, no cookies and no third-party trackers. To count readers it keeps a random id in your
          browser&apos;s local storage, and it records which pages you open, what you click and how long the page is in
          front of you. Your IP address is never stored; only the country your request came from is kept. Clearing site
          data resets the id.
        </p>
      </section>
    </div>
  );
}
