import Link from "next/link";
import { LiveStatus } from "./LiveStatus";
import { SectionNav } from "./SectionNav";
import { ThemeToggle } from "./ThemeToggle";

export function SiteHeader() {
  const today = new Date().toLocaleDateString("en-GB", {
    weekday: "long", day: "numeric", month: "long", year: "numeric", timeZone: "Asia/Kolkata",
  });
  return (
    <header className="sticky top-0 z-30 border-b border-rule bg-paper/90 backdrop-blur supports-[backdrop-filter]:bg-paper/75">
      <div className="mx-auto flex max-w-[1240px] items-center gap-4 px-4 pt-3 sm:px-6">
        <Link href="/" className="group flex items-baseline gap-2" aria-label="Lede home">
          <span className="headline text-[28px] font-semibold leading-none tracking-tight">Lede</span>
          <span className="hidden h-1.5 w-1.5 rounded-full bg-accent sm:inline-block" aria-hidden />
        </Link>
        <p className="hidden text-[13px] text-ink-3 md:block">
          Every story once. Summarised, sourced, live.
        </p>
        <div className="ml-auto flex items-center gap-2">
          <form action="/search" className="relative hidden sm:block" role="search">
            <input
              name="q"
              type="search"
              placeholder="Search stories"
              aria-label="Search stories"
              className="h-8 w-44 rounded-full border border-rule bg-card pl-8 pr-3 text-[13px] text-ink placeholder:text-ink-3 focus:w-60 focus:border-rule-2 focus:outline-none transition-[width]"
            />
            <svg className="pointer-events-none absolute left-2.5 top-2 h-4 w-4 text-ink-3" viewBox="0 0 20 20" fill="none" aria-hidden>
              <circle cx="9" cy="9" r="5.5" stroke="currentColor" strokeWidth="1.6" />
              <path d="m13.5 13.5 3.5 3.5" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
            </svg>
          </form>
          <Link href="/search" className="grid h-8 w-8 place-items-center rounded-full text-ink-2 hover:bg-chip sm:hidden" aria-label="Search">
            <svg className="h-4 w-4" viewBox="0 0 20 20" fill="none" aria-hidden>
              <circle cx="9" cy="9" r="5.5" stroke="currentColor" strokeWidth="1.6" />
              <path d="m13.5 13.5 3.5 3.5" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
            </svg>
          </Link>
          <ThemeToggle />
        </div>
      </div>
      <div className="mx-auto flex max-w-[1240px] items-center gap-4 px-4 sm:px-6">
        <SectionNav />
        <div className="ml-auto flex shrink-0 items-center gap-3 pl-2">
          <span className="hidden text-[12px] text-ink-3 xl:inline">{today}</span>
          <LiveStatus />
        </div>
      </div>
    </header>
  );
}
