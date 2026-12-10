"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { SECTIONS } from "@/lib/format";

export function SectionNav() {
  const path = usePathname();
  const active = path === "/" ? "top" : path.startsWith("/s/") ? path.split("/")[2] : null;
  return (
    <nav aria-label="Sections" className="no-scrollbar -mx-1 flex overflow-x-auto">
      {SECTIONS.map((s) => {
        const on = s.slug === active;
        return (
          <Link
            key={s.slug}
            href={s.slug === "top" ? "/" : `/s/${s.slug}`}
            aria-current={on ? "page" : undefined}
            className={`relative shrink-0 px-2.5 py-2.5 text-[13.5px] transition-colors ${
              on ? "font-semibold text-ink" : "text-ink-2 hover:text-ink"
            }`}
          >
            {s.label}
            {on && <span className="absolute inset-x-2.5 -bottom-px h-[2px] bg-accent" aria-hidden />}
          </Link>
        );
      })}
    </nav>
  );
}
