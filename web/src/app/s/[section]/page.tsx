import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { Feed } from "@/components/Feed";
import { SECTIONS, sectionLabel } from "@/lib/format";

export const revalidate = 30;

export function generateStaticParams() {
  return SECTIONS.filter((s) => s.slug !== "top").map((s) => ({ section: s.slug }));
}

export async function generateMetadata({ params }: { params: Promise<{ section: string }> }): Promise<Metadata> {
  const { section } = await params;
  return { title: sectionLabel(section) };
}

export default async function SectionPage({ params }: { params: Promise<{ section: string }> }) {
  const { section } = await params;
  if (!SECTIONS.some((s) => s.slug === section) || section === "top") notFound();
  return <Feed section={section} />;
}
