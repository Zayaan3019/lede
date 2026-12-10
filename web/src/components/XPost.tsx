import Link from "next/link";
import type { XPost } from "@/lib/api";
import { compact, storyPath } from "@/lib/format";
import { TimeAgo } from "./TimeAgo";

function linkify(text: string) {
  const parts = text.split(/(https?:\/\/\S+)/g);
  return parts.map((p, i) =>
    /^https?:\/\//.test(p) ? (
      <span key={i} className="text-ink-3 underline decoration-rule-2 underline-offset-2">
        {p.replace(/^https?:\/\/(www\.)?/, "").slice(0, 28)}
        {p.length > 36 ? "…" : ""}
      </span>
    ) : (
      <span key={i}>{p}</span>
    ),
  );
}

export function XPostCard({ p, compactView = false, storyId }: { p: XPost; compactView?: boolean; storyId?: number }) {
  return (
    <div className="rounded-md border border-rule bg-card p-3.5">
      <div className="flex items-center gap-2.5">
        {p.avatar ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={p.avatar} alt="" width={28} height={28} loading="lazy" referrerPolicy="no-referrer" className="h-7 w-7 rounded-full bg-chip" />
        ) : (
          <span className="grid h-7 w-7 place-items-center rounded-full bg-chip text-[12px]">𝕏</span>
        )}
        <div className="min-w-0 leading-tight">
          <div className="truncate text-[13px] font-semibold">{p.name ?? p.source_name}</div>
          <div className="truncate text-[12px] text-ink-3">
            @{p.handle} · <TimeAgo iso={p.published_at} />
          </div>
        </div>
        <a
          href={p.url}
          target="_blank"
          rel="noopener noreferrer"
          data-track="click_x"
          data-story={storyId ?? p.story_id}
          className="ml-auto rounded-full px-2 py-1 text-[12px] font-medium text-ink-2 hover:bg-chip"
          aria-label={`Open post by @${p.handle} on X`}
        >
          View on 𝕏 ↗
        </a>
      </div>
      <p className={`mt-2.5 whitespace-pre-line text-[14px] leading-relaxed ${compactView ? "line-clamp-4" : ""}`}>
        {linkify(p.text)}
      </p>
      {!compactView && p.image_url && (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={p.image_url} alt="" loading="lazy" referrerPolicy="no-referrer" className="mt-3 max-h-72 w-full rounded-md bg-chip object-cover" />
      )}
      <div className="tabular mt-2.5 flex gap-4 text-[12px] text-ink-3">
        <span title="Likes">♥ {compact(p.likes)}</span>
        <span title="Reposts">⟲ {compact(p.reposts)}</span>
        <span title="Replies">💬 {compact(p.replies)}</span>
        {p.views ? <span title="Views">👁 {compact(p.views)}</span> : null}
      </div>
      {p.story_headline && p.story_id && (
        <Link
          href={storyPath(p.story_id, p.story_headline)}
          data-track="click_story"
          data-story={p.story_id}
          data-section="x-rail"
          className="mt-3 block border-t border-rule pt-2.5 text-[12.5px] font-medium text-ink-2 hover:text-accent"
        >
          Full story: {p.story_headline} →
        </Link>
      )}
    </div>
  );
}
