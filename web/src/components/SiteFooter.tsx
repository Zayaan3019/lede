import Link from "next/link";

export function SiteFooter() {
  return (
    <footer className="mt-16 border-t border-rule">
      <div className="mx-auto grid max-w-[1240px] gap-6 px-4 py-10 text-[13px] text-ink-3 sm:grid-cols-[1fr_auto] sm:px-6">
        <div className="max-w-xl">
          <div className="headline text-[20px] font-semibold text-ink">Lede</div>
          <p className="mt-2 leading-relaxed">
            Lede reads newsroom feeds and X accounts every five minutes, merges duplicate coverage of the same event
            into one story, and writes a short summary from those reports only. Each point links back to the
            reports that support it. Headlines and excerpts belong to their publishers.
          </p>
        </div>
        <nav className="flex flex-wrap items-start gap-x-5 gap-y-2" aria-label="Footer">
          <Link href="/about" className="hover:text-ink">How it works</Link>
          <Link href="/about#sources" className="hover:text-ink">Sources</Link>
          <Link href="/about#privacy" className="hover:text-ink">Privacy</Link>
          <Link href="/admin" className="hover:text-ink">Operator dashboard</Link>
        </nav>
      </div>
    </footer>
  );
}
