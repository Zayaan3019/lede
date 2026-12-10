"use client";
/* eslint-disable @typescript-eslint/no-explicit-any -- admin payloads are
   loosely-typed aggregate JSON straight from SQL; typing each shape adds no safety. */

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { BarList, Columns, Empty, Legend, LineChart, type Series } from "./charts";

const RANGES = [
  { h: 24, label: "24 hours" },
  { h: 24 * 7, label: "7 days" },
  { h: 24 * 30, label: "30 days" },
];
const TABS = ["Overview", "Content", "Audience", "Sessions", "Pipeline"] as const;
type Tab = (typeof TABS)[number];

const pct = (v: number | null | undefined, d = 0) => (v == null ? "–" : `${(v * 100).toFixed(d)}%`);
const dur = (s: number | null | undefined) => {
  if (s == null) return "–";
  const v = Math.round(Number(s));
  if (v < 60) return `${v}s`;
  const m = Math.floor(v / 60);
  if (m < 60) return `${m}m ${v % 60}s`;
  return `${Math.floor(m / 60)}h ${m % 60}m`;
};
const num = (v: any) => Number(v ?? 0).toLocaleString("en-IN");
const ago = (iso?: string | null) => {
  if (!iso) return "–";
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (s < 60) return `${Math.round(s)}s ago`;
  if (s < 3600) return `${Math.round(s / 60)}m ago`;
  if (s < 86400) return `${Math.round(s / 3600)}h ago`;
  return `${Math.round(s / 86400)}d ago`;
};
const ist = (iso: string) =>
  new Date(iso).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", second: "2-digit", timeZone: "Asia/Kolkata" });

function useAdmin<T>(path: string, deps: unknown[], every = 0): { data: T | null; error: string | null; reload: () => void } {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(async () => {
    try {
      const r = await fetch(`/api/admin/data/${path}`, { cache: "no-store" });
      if (r.status === 401) {
        location.reload();
        return;
      }
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      setData(await r.json());
      setError(null);
    } catch (e) {
      setError(String(e));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  useEffect(() => {
    load();
    if (!every) return;
    const t = setInterval(load, every);
    return () => clearInterval(t);
  }, [load, every]);
  return { data, error, reload: load };
}

function Card({ title, hint, children, className = "", action }: { title: string; hint?: string; children: React.ReactNode; className?: string; action?: React.ReactNode }) {
  return (
    <section className={`rounded-lg border border-rule bg-card p-4 ${className}`}>
      <div className="mb-3 flex items-baseline justify-between gap-3">
        <div>
          <h3 className="text-[13px] font-semibold">{title}</h3>
          {hint && <p className="mt-0.5 text-[12px] text-ink-3">{hint}</p>}
        </div>
        {action}
      </div>
      {children}
    </section>
  );
}

function Stat({ label, value, hint }: { label: string; value: React.ReactNode; hint?: string }) {
  return (
    <div className="rounded-lg border border-rule bg-card px-4 py-3" title={hint}>
      <div className="text-[12px] text-ink-3">{label}</div>
      <div className="tabular mt-1 text-[24px] font-semibold leading-tight">{value}</div>
      {hint && <div className="mt-0.5 text-[11.5px] leading-snug text-ink-3">{hint}</div>}
    </div>
  );
}

function Badge({ tone, children }: { tone: "good" | "warning" | "critical" | "neutral"; children: React.ReactNode }) {
  const cls = {
    good: "bg-good/15 text-green-800 dark:text-green-300",
    warning: "bg-warning/20 text-amber-800 dark:text-amber-300",
    critical: "bg-critical/15 text-red-700 dark:text-red-300",
    neutral: "bg-chip text-ink-2",
  }[tone];
  const icon = { good: "●", warning: "▲", critical: "■", neutral: "○" }[tone];
  return (
    <span className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11.5px] font-medium ${cls}`}>
      <span aria-hidden className="text-[8px]">{icon}</span>
      {children}
    </span>
  );
}

function Table({ head, rows, empty = "Nothing yet." }: { head: React.ReactNode[]; rows: React.ReactNode[][]; empty?: string }) {
  if (!rows.length) return <p className="py-6 text-center text-[13px] text-ink-3">{empty}</p>;
  return (
    <div className="-mx-4 overflow-x-auto">
      <table className="tabular w-full min-w-[560px] text-[12.5px]">
        <thead>
          <tr className="border-b border-rule text-left text-ink-3">
            {head.map((h, i) => (
              <th key={i} className={`px-4 py-2 font-medium ${i ? "text-right" : ""}`}>{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} className="border-b border-rule/70 last:border-0 hover:bg-chip/60">
              {r.map((c, j) => (
                <td key={j} className={`px-4 py-2 align-top ${j ? "text-right" : ""}`}>{c}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const TRAFFIC: Series[] = [
  { key: "visitors", label: "Unique visitors", color: "var(--series-1)" },
  { key: "pageviews", label: "Page views", color: "var(--series-2)" },
];

// ------------------------------------------------------------------ tabs

function Realtime() {
  const { data } = useAdmin<any>("realtime", [], 15000);
  return (
    <Card title="Right now" hint="Visitors active in the last 5 minutes · refreshes every 15 s"
      action={<span className="flex items-center gap-1.5 text-[12px] text-ink-3"><span className="live-dot h-2 w-2 rounded-full bg-live" />live</span>}>
      <div className="grid gap-4 md:grid-cols-[200px_1fr_1.2fr]">
        <div>
          <div className="tabular text-[44px] font-semibold leading-none">{data?.active?.visitors ?? "–"}</div>
          <div className="mt-1 text-[12px] text-ink-3">active visitors · {data?.active?.sessions ?? 0} sessions</div>
          <div className="mt-3">
            <Columns height={48} data={(data?.per_minute ?? []).map((r: any) => ({ label: new Date(r.t).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: "Asia/Kolkata" }), value: r.visitors }))} unit="visitors" />
          </div>
        </div>
        <div>
          <div className="mb-1.5 text-[12px] font-medium text-ink-3">Pages being read</div>
          <BarList rows={(data?.pages ?? []).map(([path, n]: [string, number]) => ({ label: path, value: n }))} empty="Nobody on the site this minute." />
        </div>
        <div className="min-w-0">
          <div className="mb-1.5 text-[12px] font-medium text-ink-3">Latest activity</div>
          <ul className="max-h-[170px] space-y-1 overflow-y-auto text-[12px]">
            {(data?.feed ?? []).map((e: any, i: number) => (
              <li key={i} className="flex gap-2">
                <span className="tabular w-14 shrink-0 text-ink-3">{ago(e.ts)}</span>
                <span className="w-20 shrink-0 font-medium">{e.type.replace("_", " ")}</span>
                <span className="truncate text-ink-2">{e.headline ?? e.target_domain ?? e.path}</span>
                <span className="ml-auto shrink-0 text-ink-3">{e.country ?? ""} {e.device ?? ""}</span>
              </li>
            ))}
            {!data?.feed?.length && <li className="text-ink-3">No events yet.</li>}
          </ul>
        </div>
      </div>
    </Card>
  );
}

function Overview({ hours }: { hours: number }) {
  const { data } = useAdmin<any>(`overview?hours=${hours}`, [hours], 60000);
  const { data: aud } = useAdmin<any>(`audience?hours=${hours}`, [hours], 60000);
  const k = data?.kpi;
  const v = data?.visitors;
  const c = data?.clicks;
  const f = aud?.funnel;
  const funnel = f ? [
    { label: "Landed on Lede", value: f.landed },
    { label: "Opened a story", value: f.opened_story },
    { label: "Read 75% of a story", value: f.read_75 },
    { label: "Clicked through to a source", value: f.clicked_source },
  ] : [];
  return (
    <div className="space-y-4">
      <Realtime />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5">
        <Stat label="Unique visitors" value={num(k?.visitors)} hint={`${num(v?.new)} new · ${num(v?.returning)} returning`} />
        <Stat label="Sessions" value={num(k?.sessions)} hint={`${Number(v?.sessions_per_visitor ?? 0).toFixed(2)} per visitor`} />
        <Stat label="Page views" value={num(k?.pageviews)} hint={`${Number(k?.pages_per_session ?? 0).toFixed(2)} per session`} />
        <Stat label="Avg engaged time" value={dur(k?.avg_engaged_s)} hint={`median ${dur(k?.median_engaged_s)} · tab visible and active`} />
        <Stat label="Avg session length" value={dur(k?.avg_session_s)} hint={`median ${dur(k?.median_session_s)} · first to last event`} />
        <Stat label="Bounce rate" value={pct(k?.bounce_rate)} hint="one page view and no interaction" />
        <Stat label="Feed click-through" value={pct(data?.ctr, 1)} hint={`${num(c?.story_clicks)} story clicks / ${num(c?.impressions)} card impressions`} />
        <Stat label="Clicks to sources" value={num(c?.source_clicks)} hint={`${num(c?.x_clicks)} more to posts on X`} />
        <Stat label="Sessions reading a story" value={k?.sessions ? pct(k.sessions_reading / k.sessions) : "–"} hint={`${num(k?.sessions_reading)} sessions`} />
        <Stat label="Searches" value={num(c?.searches)} hint="see Content for the queries" />
      </div>
      <div className="grid gap-4 lg:grid-cols-[1.6fr_1fr]">
        <Card title="Traffic" hint={`Per ${data?.bucket ?? "hour"}, times in IST`} action={<Legend series={TRAFFIC} />}>
          <LineChart data={data?.series ?? []} series={TRAFFIC} bucket={data?.bucket} />
        </Card>
        <Card title="Reader funnel" hint="Sessions reaching each step">
          {funnel.length && funnel[0].value ? (
            <ul className="space-y-2.5">
              {funnel.map((s, i) => (
                <li key={s.label}>
                  <div className="flex justify-between text-[12.5px]">
                    <span>{s.label}</span>
                    <span className="tabular font-semibold">{num(s.value)} <span className="font-normal text-ink-3">{i ? pct(s.value / funnel[0].value) : ""}</span></span>
                  </div>
                  <div className="mt-1 h-2 rounded-[4px] bg-chip">
                    <div className="h-2 rounded-[4px] bg-series-1" style={{ width: `${(s.value / funnel[0].value) * 100}%` }} />
                  </div>
                </li>
              ))}
            </ul>
          ) : <Empty height={150} />}
        </Card>
      </div>
    </div>
  );
}

function Content({ hours }: { hours: number }) {
  const { data } = useAdmin<any>(`content?hours=${hours}`, [hours], 60000);
  const scrollLabels = ["0–25%", "25–50%", "50–75%", "75–100%"];
  return (
    <div className="space-y-4">
      <Card title="What readers opened" hint="Per story: views, unique readers, feed click-through, engaged time per reader, scroll depth, clicks out">
        <Table
          head={["Story", "Views", "Readers", "Feed CTR", "Engaged / reader", "Avg scroll", "Source clicks", "X clicks"]}
          rows={(data?.top_stories ?? []).map((s: any) => [
            <Link key={s.id} href={`/story/${s.id}`} className="line-clamp-2 max-w-[380px] font-medium hover:text-accent">{s.headline}</Link>,
            num(s.views), num(s.readers), s.impressions ? pct(s.ctr, 1) : "–", dur(s.engaged_per_reader_s),
            s.avg_scroll == null ? "–" : `${Math.round(s.avg_scroll)}%`, num(s.source_clicks), num(s.x_clicks),
          ])}
          empty="No story has been opened in this range yet."
        />
      </Card>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Where readers clicked out" hint="Outbound clicks by publisher (articles and X posts)">
          <BarList rows={(data?.outbound ?? []).map((r: any) => ({ label: r.domain, value: Number(r.clicks), sub: `${r.visitors} readers` }))} valueLabel="clicks" />
        </Card>
        <Card title="Latest clicks" hint="Every story-card, source and X click, newest first">
          <ul className="max-h-[260px] space-y-1.5 overflow-y-auto text-[12.5px]">
            {(data?.recent_clicks ?? []).map((e: any, i: number) => (
              <li key={i} className="flex gap-2">
                <span className="tabular w-16 shrink-0 text-ink-3">{ago(e.ts)}</span>
                <Badge tone="neutral">{e.type === "click_story" ? "story" : e.type === "click_x" ? "𝕏" : "source"}</Badge>
                <span className="min-w-0 truncate">{e.type === "click_story" ? e.headline : `${e.target_domain ?? ""} · ${e.headline ?? ""}`}</span>
              </li>
            ))}
            {!data?.recent_clicks?.length && <li className="py-6 text-center text-ink-3">No clicks yet.</li>}
          </ul>
        </Card>
        <Card title="Clicks by card position" hint="Position 1 is the lead story; tests whether ranking puts the right story first">
          <Columns data={(data?.positions ?? []).map((r: any) => ({ label: `#${Number(r.position) + 1}`, value: Number(r.clicks) }))} unit="clicks" />
        </Card>
        <Card title="Story scroll depth" hint="How far readers got before leaving a story page">
          <Columns data={scrollLabels.map((l, i) => ({ label: l, value: Number((data?.scroll ?? []).find((r: any) => Number(r.bucket) === i + 1)?.n ?? 0) }))} unit="page exits" />
        </Card>
        <Card title="Sections" hint="Section pages viewed">
          <BarList rows={(data?.sections ?? []).map((r: any) => ({ label: r.section, value: Number(r.views), sub: `${r.visitors} visitors` }))} valueLabel="views" />
        </Card>
        <Card title="Searches" hint="Most frequent queries; 0 results marks a coverage gap">
          <BarList rows={(data?.searches ?? []).map((r: any) => ({ label: r.q, value: Number(r.n), sub: Number(r.min_results) === 0 ? "0 results" : `${r.min_results}+ results` }))} valueLabel="searches" />
        </Card>
      </div>
    </div>
  );
}

function Audience({ hours }: { hours: number }) {
  const { data } = useAdmin<any>(`audience?hours=${hours}`, [hours], 60000);
  const dim = (rows: any[]) => (rows ?? []).map((r) => ({ label: r.key, value: Number(r.visitors), sub: `${r.sessions} sessions` }));
  const hoursData = Array.from({ length: 24 }, (_, h) => ({ label: `${h}`, value: Number((data?.hours_ist ?? []).find((r: any) => r.hour === h)?.sessions ?? 0) }));
  return (
    <div className="grid gap-4 lg:grid-cols-3">
      <Card title="Referrers" hint="Where visitors came from"><BarList rows={dim(data?.referrers)} valueLabel="visitors" /></Card>
      <Card title="Campaigns" hint="utm_source / ref"><BarList rows={dim(data?.utm)} valueLabel="visitors" /></Card>
      <Card title="Countries" hint="From the CDN edge; IPs are never stored"><BarList rows={dim(data?.countries)} valueLabel="visitors" /></Card>
      <Card title="Devices"><BarList rows={dim(data?.devices)} valueLabel="visitors" /></Card>
      <Card title="Browsers"><BarList rows={dim(data?.browsers)} valueLabel="visitors" /></Card>
      <Card title="Operating systems"><BarList rows={dim(data?.os)} valueLabel="visitors" /></Card>
      <Card title="Time of day" hint="Sessions by hour started, IST" className="lg:col-span-3">
        <Columns data={hoursData} unit="sessions" />
      </Card>
    </div>
  );
}

function Sessions() {
  const { data } = useAdmin<any>("sessions?limit=40", [], 30000);
  const [open, setOpen] = useState<string | null>(null);
  const rows = data?.sessions ?? [];
  return (
    <Card title="Recent sessions" hint="Each visit's path through the site: pages, story clicks, outbound clicks, searches">
      {!rows.length && <Empty text="No sessions recorded yet." />}
      <ul className="divide-y divide-rule">
        {rows.map((s: any) => {
          const m = s.meta ?? {};
          const journey = s.journey ?? [];
          const length = (new Date(s.finish).getTime() - new Date(s.start).getTime()) / 1000;
          return (
            <li key={s.session_id} className="py-2.5">
              <button className="flex w-full flex-wrap items-center gap-x-3 gap-y-1 text-left text-[12.5px]" onClick={() => setOpen(open === s.session_id ? null : s.session_id)} aria-expanded={open === s.session_id}>
                <span className="tabular w-32 text-ink-3">{ist(s.start)}</span>
                <Badge tone={m.is_new_visitor ? "good" : "neutral"}>{m.is_new_visitor ? "new" : "returning"}</Badge>
                <span>{m.country ?? "??"} · {m.device} · {m.browser} on {m.os}</span>
                <span className="text-ink-3">{m.referrer_domain ? `from ${m.referrer_domain}` : "direct"}</span>
                <span className="tabular ml-auto text-ink-2">{journey.filter((e: any) => e.type === "pageview").length} pages · {dur(length)} · engaged {dur(s.engaged_s)}</span>
                <span className="text-ink-3">{open === s.session_id ? "▲" : "▼"}</span>
              </button>
              {open === s.session_id && (
                <ol className="mt-2 space-y-1 border-l border-rule pl-4 text-[12.5px]">
                  {journey.map((e: any, i: number) => (
                    <li key={i} className="flex gap-2">
                      <span className="tabular w-16 shrink-0 text-ink-3">+{dur((new Date(e.ts).getTime() - new Date(s.start).getTime()) / 1000)}</span>
                      <span className="w-24 shrink-0 font-medium">{e.type.replace("_", " ")}</span>
                      <span className="min-w-0 text-ink-2">
                        {e.type === "search" ? `“${e.q}”` : e.type === "click_source" || e.type === "click_x" ? `${e.target} · ${e.headline ?? ""}` : e.headline ?? e.path}
                        {e.type === "scroll" && ` ${e.value}%`}
                        {e.type === "page_leave" && e.value ? ` after ${dur(e.value / 1000)}` : ""}
                      </span>
                    </li>
                  ))}
                </ol>
              )}
            </li>
          );
        })}
      </ul>
    </Card>
  );
}

function Pipeline() {
  const { data, reload } = useAdmin<any>("pipeline", [], 30000);
  const [requested, setRequested] = useState(false);
  const runs = data?.runs ?? [];
  const last = runs[0];
  const okRuns = runs.filter((r: any) => r.status === "ok" || r.status === "partial");
  const avgDur = okRuns.length ? okRuns.reduce((a: number, r: any) => a + Number(r.duration_s ?? 0), 0) / okRuns.length : null;
  const st = data?.stories;
  const d = data?.dedup;
  const failingSources = (data?.sources ?? []).filter((s: any) => s.consecutive_failures > 0);
  const tone = (s: any) => (s.consecutive_failures >= 3 ? "critical" : s.consecutive_failures > 0 ? "warning" : s.last_ok_at ? "good" : "neutral");
  const refresh = async () => {
    setRequested(true);
    await fetch("/api/admin/data/refresh", { method: "POST" });
    setTimeout(reload, 4000);
  };
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        <Stat label="Last cycle" value={ago(last?.finished_at ?? last?.started_at)} hint={last ? `${last.status} · ${dur(last.duration_s)}` : undefined} />
        <Stat label="Cycles (last 40)" value={`${okRuns.length}/${runs.length}`} hint={`completed · avg ${dur(avgDur)}`} />
        <Stat label="Live stories (24h)" value={num(st?.live)} hint={`${num(st?.multi_source)} with 2+ outlets · max ${st?.max_sources ?? 0}`} />
        <Stat label="Dedup ratio (24h)" value={d?.stories_24h ? `${(d.items_24h / d.stories_24h).toFixed(2)}×` : "–"} hint={`${num(d?.items_24h)} reports → ${num(d?.stories_24h)} stories`} />
        <Stat label="Median ingest lag" value={dur(d?.median_ingest_lag_s)} hint={`publish → stored · X ${dur(d?.median_x_lag_s)}`} />
        <Stat label="AI summaries (24h)" value={num(st?.llm_summaries)} hint={`${num(st?.extractive)} extractive while queued`} />
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <Card title="How reports were matched" hint="Items in the last 24h by clustering decision">
          <BarList rows={d ? [
            { label: "Started a new story", value: Number(d.seeds) },
            { label: "Embedding match", value: Number(d.by_embed) },
            { label: "Grey band, confirmed by LLM", value: Number(d.by_llm) },
            { label: "Identical wire copy", value: Number(d.by_title) },
            { label: "X post → linked article", value: Number(d.by_link) },
          ] : []} valueLabel="items" />
        </Card>
        <Card title="Outlets per story" hint="Live stories by number of distinct news outlets (0 = X posts only; 8 = 8+)">
          <Columns data={(data?.size_hist ?? []).map((r: any) => ({ label: Number(r.n) === 0 ? "X only" : `${r.n}`, value: Number(r.stories) }))} unit="stories" />
        </Card>
        <Card title="Stories by section (24h)">
          <BarList rows={(data?.sections ?? []).map((r: any) => ({ label: r.section, value: Number(r.stories) }))} valueLabel="stories" />
        </Card>
      </div>

      <Card title="Ingestion cycles" hint={`Every ${Math.round((data?.config?.cycle_seconds ?? 300) / 60)} minutes; RSS uses conditional GET, so unchanged feeds cost a 304`}
        action={<button onClick={refresh} disabled={requested} className="rounded-md border border-rule-2 px-3 py-1 text-[12.5px] font-medium hover:bg-chip disabled:opacity-60">{requested ? "Requested ✓" : "Run a cycle now"}</button>}>
        <Table
          head={["Started (IST)", "Status", "Duration", "New reports", "of which X", "New stories", "Feeds 304", "X fallbacks", "LLM briefs"]}
          rows={runs.slice(0, 15).map((r: any) => [
            <span key="t" className="whitespace-nowrap">{ist(r.started_at)} <span className="text-ink-3">{r.trigger === "schedule" ? "" : `(${r.trigger})`}</span></span>,
            <Badge key="s" tone={r.status === "ok" ? "good" : r.status === "partial" ? "warning" : r.status === "running" ? "neutral" : "critical"}>{r.status}</Badge>,
            dur(r.duration_s), num(r.new_items), num(r.new_x), num(r.new_stories), num(r.not_modified), num(r.x_fallbacks), num(r.llm_summaries),
          ])}
        />
        {runs.find((r: any) => r.error) && (
          <p className="mt-3 rounded-md bg-critical/10 px-3 py-2 text-[12px]">Last error: {runs.find((r: any) => r.error).error}</p>
        )}
      </Card>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="X ingestion routes (24h)" hint="No paid API: FxTwitter's open API first, X's own embed-timeline JSON as automatic fallback">
          <Table head={["Route", "Attempts", "Success", "Posts", "p50 latency"]}
            rows={(data?.x_routes ?? []).map((r: any) => [r.strategy, num(r.attempts), pct(r.success_rate), num(r.items), `${Math.round(r.p50_ms ?? 0)} ms`])} />
        </Card>
        <Card title="LLM usage (24h)" hint={`Model chain: ${(data?.config?.llm_models ?? []).join(" → ")} → extractive`}>
          <Table head={["Model", "Purpose", "Calls", "Success", "p50", "p95", "Tokens in/out"]}
            rows={(data?.llm ?? []).map((r: any) => [r.model, r.purpose, num(r.calls), pct(r.success_rate), `${Math.round(r.p50_ms ?? 0)} ms`, `${Math.round(r.p95_ms ?? 0)} ms`, `${num(r.in_tokens)} / ${num(r.out_tokens)}`])} />
          {data?.llm_errors?.length > 0 && (
            <details className="mt-3 text-[12px]">
              <summary className="cursor-pointer text-ink-3">Recent LLM errors ({data.llm_errors.length})</summary>
              <ul className="mt-2 space-y-1">
                {data.llm_errors.map((e: any, i: number) => (
                  <li key={i} className="truncate"><span className="text-ink-3">{ago(e.ts)} · {e.model}:</span> {e.error}</li>
                ))}
              </ul>
            </details>
          )}
        </Card>
      </div>

      <Card title="Source health" hint={failingSources.length ? `${failingSources.length} source(s) failing right now` : "All sources answering"}>
        <Table
          head={["Source", "Type", "Status", "Last success", "Items 24h", "Success 24h", "Latency", "Route"]}
          rows={(data?.sources ?? []).map((s: any) => [
            <span key="n" className="whitespace-nowrap">{s.name}{s.handle ? <span className="text-ink-3"> @{s.handle}</span> : null}</span>,
            s.kind === "x" ? "𝕏" : "RSS",
            <Badge key="b" tone={tone(s) as any}>{s.consecutive_failures ? `${s.consecutive_failures} fails` : s.last_ok_at ? "ok" : "pending"}</Badge>,
            ago(s.last_ok_at), num(s.items_24h), pct(s.success_24h), s.last_latency_ms ? `${s.last_latency_ms} ms` : "–", s.last_strategy ?? "–",
          ])}
        />
      </Card>

      {data?.config && (
        <Card title="Effective configuration">
          <dl className="tabular grid grid-cols-2 gap-x-6 gap-y-1 text-[12.5px] md:grid-cols-4">
            {Object.entries(data.config).map(([k, v]) => (
              <div key={k} className="flex justify-between gap-3 border-b border-rule/60 py-1">
                <dt className="text-ink-3">{k}</dt>
                <dd className="truncate font-medium">{Array.isArray(v) ? v.join(", ") : String(v)}</dd>
              </div>
            ))}
          </dl>
        </Card>
      )}
    </div>
  );
}

export function Dashboard() {
  const [tab, setTab] = useState<Tab>("Overview");
  const [hours, setHours] = useState(24);
  return (
    <div className="py-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="kicker text-accent">Operator dashboard</p>
          <h1 className="headline mt-1 text-[32px] font-semibold">Lede analytics</h1>
          <p className="mt-1 text-[13px] text-ink-3">First-party, cookie-less. Visitors are random ids in localStorage; no IPs stored.</p>
        </div>
        <form action="/api/admin/logout" method="post">
          <button className="rounded-md border border-rule-2 px-3 py-1.5 text-[12.5px] hover:bg-chip">Sign out</button>
        </form>
      </div>
      <div className="sticky top-[88px] z-20 -mx-4 mt-5 flex flex-wrap items-center justify-between gap-3 border-b border-rule bg-paper/95 px-4 py-2 backdrop-blur">
        <div className="flex gap-1" role="tablist">
          {TABS.map((t) => (
            <button key={t} role="tab" aria-selected={tab === t} onClick={() => setTab(t)}
              className={`rounded-md px-3 py-1.5 text-[13px] ${tab === t ? "bg-ink font-medium text-paper" : "text-ink-2 hover:bg-chip"}`}>
              {t}
            </button>
          ))}
        </div>
        {tab !== "Sessions" && tab !== "Pipeline" && (
          <div className="flex gap-1 rounded-md border border-rule p-0.5" aria-label="Time range">
            {RANGES.map((r) => (
              <button key={r.h} onClick={() => setHours(r.h)} aria-pressed={hours === r.h}
                className={`rounded px-2.5 py-1 text-[12.5px] ${hours === r.h ? "bg-chip font-medium" : "text-ink-3 hover:text-ink"}`}>
                {r.label}
              </button>
            ))}
          </div>
        )}
      </div>
      <div className="mt-5">
        {tab === "Overview" && <Overview hours={hours} />}
        {tab === "Content" && <Content hours={hours} />}
        {tab === "Audience" && <Audience hours={hours} />}
        {tab === "Sessions" && <Sessions />}
        {tab === "Pipeline" && <Pipeline />}
      </div>
    </div>
  );
}
