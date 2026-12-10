import Link from "next/link";

export default function NotFound() {
  return (
    <div className="py-28 text-center">
      <p className="kicker text-accent">404</p>
      <h1 className="headline mt-2 text-4xl font-semibold">This story has moved on.</h1>
      <p className="mt-3 text-ink-2">Stories older than two weeks drop out of Lede, and merged stories redirect to the one they joined.</p>
      <Link href="/" className="mt-6 inline-block rounded-md bg-ink px-4 py-2 text-[14px] font-medium text-paper">
        Back to top stories
      </Link>
    </div>
  );
}
