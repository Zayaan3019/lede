import Link from "next/link";
import type { Outlet, StoryCard } from "@/lib/api";
import { compact, favicon, sectionLabel, storyPath } from "@/lib/format";
import { TimeAgo } from "./TimeAgo";

export function OutletStack({ outlets, max = 4 }: { outlets: Outlet[]; max?: number }) {
  const shown = outlets.slice(0, max);
  return (
    <span className="flex items-center">
      {shown.map((o, i) => (
        // eslint-disable-next-line @next/next/no-img-element
        <img
          key={o.name}
          src={favicon(o.domain)}
          alt=""
          title={o.name}
          width={16}
          height={16}
          loading="lazy"
          className={`h-4 w-4 rounded-full border border-card bg-card object-cover ${i ? "-ml-1.5" : ""}`}
        />
      ))}
    </span>
  );
}

function sourceLine(s: StoryCard): string {
  const names = s.outlets.map((o) => o.name);
  if (names.length === 0) return s.n_x ? "Reported on X" : "";
  if (names.length <= 2) return names.join(" and ");
  return `${names.slice(0, 2).join(", ")} +${names.length - 2}`;
}

export function StoryMeta({ s, showSection = false }: { s: StoryCard; showSection?: boolean }) {
  return (
    <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[12px] text-ink-3">
      {s.developing && (
        <span className="kicker rounded-sm bg-accent-soft px-1.5 py-0.5 text-[10px] text-accent">Developing</span>
      )}
      {showSection && <span className="kicker text-[10px] text-ink-2">{sectionLabel(s.section)}</span>}
      {s.outlets.length > 0 && <OutletStack outlets={s.outlets} />}
      <span className="text-ink-2">{sourceLine(s)}</span>
      {s.n_sources > 1 && (
        <span className="tabular rounded-full bg-chip px-1.5 py-px font-medium text-ink-2" title="Distinct outlets merged into this story">
          {s.n_sources} sources
        </span>
      )}
      {s.n_x > 0 && (
        <span className="tabular" title={`${s.n_x} X posts, ${s.x_engagement} engagements`}>
          𝕏 {s.n_x}
          {s.x_engagement > 0 && <span className="text-ink-3"> · {compact(s.x_engagement)}</span>}
        </span>
      )}
      <span aria-hidden>·</span>
      <TimeAgo iso={s.last_item_at} />
    </div>
  );
}

function Img({ src, className }: { src: string; className: string }) {
  return (
    // Publisher images are hot-linked as-is; next/image would proxy every
    // outlet's CDN through ours.
    // eslint-disable-next-line @next/next/no-img-element
    <img src={src} alt="" loading="lazy" referrerPolicy="no-referrer" className={className} />
  );
}

export function LeadStory({ s, pos, section }: { s: StoryCard; pos: number; section: string }) {
  return (
    <article data-impression={s.id} className="group grid gap-5 border-b border-rule pb-7 md:grid-cols-[1.25fr_1fr]">
      <div className="order-2 md:order-1">
        <Link href={storyPath(s.id, s.headline)} data-track="click_story" data-story={s.id} data-pos={pos} data-section={section}>
          <h2 className="headline text-[30px] font-semibold leading-[1.12] group-hover:text-accent sm:text-[38px]">
            {s.headline}
          </h2>
        </Link>
        {s.summary && <p className="prose-lede mt-3 text-[16.5px] leading-relaxed text-ink-2">{s.summary}</p>}
        <div className="mt-4">
          <StoryMeta s={s} showSection={section === "top" || section === "latest"} />
        </div>
      </div>
      {s.image_url && (
        <Link href={storyPath(s.id, s.headline)} className="order-1 md:order-2" tabIndex={-1} aria-hidden
          data-track="click_story" data-story={s.id} data-pos={pos} data-section={section} data-label="image">
          <Img src={s.image_url} className="aspect-[16/10] w-full rounded-sm bg-chip object-cover" />
        </Link>
      )}
    </article>
  );
}

export function StoryTile({ s, pos, section, withImage = true }: { s: StoryCard; pos: number; section: string; withImage?: boolean }) {
  return (
    <article data-impression={s.id} className="group flex flex-col">
      {withImage && s.image_url && (
        <Link href={storyPath(s.id, s.headline)} tabIndex={-1} aria-hidden data-track="click_story" data-story={s.id}
          data-pos={pos} data-section={section} data-label="image" className="mb-3">
          <Img src={s.image_url} className="aspect-[16/9] w-full rounded-sm bg-chip object-cover" />
        </Link>
      )}
      <Link href={storyPath(s.id, s.headline)} data-track="click_story" data-story={s.id} data-pos={pos} data-section={section}>
        <h3 className="headline text-[20px] font-semibold leading-snug group-hover:text-accent">{s.headline}</h3>
      </Link>
      {s.summary && <p className="prose-lede mt-2 line-clamp-3 text-[14.5px] leading-relaxed text-ink-2">{s.summary}</p>}
      <div className="mt-3">
        <StoryMeta s={s} showSection={section === "top" || section === "latest"} />
      </div>
    </article>
  );
}

export function StoryRow({ s, pos, section }: { s: StoryCard; pos: number; section: string }) {
  return (
    <article data-impression={s.id} className="group grid grid-cols-[1fr_auto] gap-4 border-b border-rule py-5 last:border-b-0">
      <div className="min-w-0">
        <Link href={storyPath(s.id, s.headline)} data-track="click_story" data-story={s.id} data-pos={pos} data-section={section}>
          <h3 className="headline text-[19px] font-semibold leading-snug group-hover:text-accent">{s.headline}</h3>
        </Link>
        {s.summary && <p className="prose-lede mt-1.5 line-clamp-2 text-[14.5px] leading-relaxed text-ink-2">{s.summary}</p>}
        <div className="mt-2.5">
          <StoryMeta s={s} showSection={section === "top" || section === "latest"} />
        </div>
      </div>
      {s.image_url && (
        <Link href={storyPath(s.id, s.headline)} tabIndex={-1} aria-hidden data-track="click_story" data-story={s.id}
          data-pos={pos} data-section={section} data-label="image" className="hidden sm:block">
          <Img src={s.image_url} className="h-[84px] w-[128px] rounded-sm bg-chip object-cover" />
        </Link>
      )}
    </article>
  );
}
