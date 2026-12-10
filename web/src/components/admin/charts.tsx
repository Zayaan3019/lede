"use client";
/* eslint-disable @typescript-eslint/no-explicit-any -- admin payloads are
   loosely-typed aggregate JSON straight from SQL; typing each shape adds no safety. */

import { useEffect, useRef, useState } from "react";

const fmtNum = (v: number) => (Math.abs(v) >= 1000 ? `${(v / 1000).toFixed(1)}K` : `${Math.round(v * 10) / 10}`);

function useWidth<T extends HTMLElement>(): [React.RefObject<T | null>, number] {
  const ref = useRef<T>(null);
  const [w, setW] = useState(600);
  useEffect(() => {
    if (!ref.current) return;
    const ro = new ResizeObserver((e) => setW(Math.max(240, e[0].contentRect.width)));
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, []);
  return [ref, w];
}

export type Series = { key: string; label: string; color: string };

/** Time-series line chart: 2px lines, recessive grid, crosshair + tooltip on hover. */
export function LineChart({
  data, series, height = 220, timeKey = "t", bucket = "hour",
}: { data: Record<string, any>[]; series: Series[]; height?: number; timeKey?: string; bucket?: "hour" | "day" | "minute" }) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [hover, setHover] = useState<number | null>(null);
  const pad = { l: 36, r: 12, t: 10, b: 24 };
  const iw = width - pad.l - pad.r;
  const ih = height - pad.t - pad.b;
  const max = Math.max(1, ...data.flatMap((d) => series.map((s) => Number(d[s.key] ?? 0))));
  const niceMax = (() => {
    const p = Math.pow(10, Math.floor(Math.log10(max)));
    return Math.ceil(max / p) * p;
  })();
  const x = (i: number) => pad.l + (data.length <= 1 ? iw / 2 : (i / (data.length - 1)) * iw);
  const y = (v: number) => pad.t + ih - (v / niceMax) * ih;
  const label = (iso: string) => {
    const d = new Date(iso);
    return bucket === "day"
      ? d.toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "Asia/Kolkata" })
      : d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: "Asia/Kolkata" });
  };
  const ticks = data.length ? [0, Math.floor((data.length - 1) / 2), data.length - 1].filter((v, i, a) => a.indexOf(v) === i) : [];

  if (!data.length) return <Empty height={height} />;
  return (
    <div ref={ref} className="relative" style={{ height }}>
      <svg width={width} height={height} role="img" aria-label={`Line chart of ${series.map((s) => s.label).join(" and ")}`}
        onMouseLeave={() => setHover(null)}
        onMouseMove={(e) => {
          const r = (e.currentTarget as SVGSVGElement).getBoundingClientRect();
          const px = e.clientX - r.left;
          const i = data.length <= 1 ? 0 : Math.round(((px - pad.l) / iw) * (data.length - 1));
          setHover(Math.max(0, Math.min(data.length - 1, i)));
        }}>
        {[0, 0.5, 1].map((f) => (
          <g key={f}>
            <line x1={pad.l} x2={width - pad.r} y1={y(niceMax * f)} y2={y(niceMax * f)} stroke="var(--rule)" strokeWidth={1} />
            <text x={pad.l - 6} y={y(niceMax * f) + 4} textAnchor="end" className="fill-ink-3 text-[10.5px] tabular">{fmtNum(niceMax * f)}</text>
          </g>
        ))}
        {ticks.map((i) => (
          <text key={i} x={x(i)} y={height - 6} textAnchor={i === 0 ? "start" : i === data.length - 1 ? "end" : "middle"}
            className="fill-ink-3 text-[10.5px]">{label(data[i][timeKey])}</text>
        ))}
        {series.map((s) => (
          <path key={s.key} fill="none" stroke={s.color} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round"
            d={data.map((d, i) => `${i ? "L" : "M"}${x(i)},${y(Number(d[s.key] ?? 0))}`).join("")} />
        ))}
        {data.length === 1 && series.map((s) => (
          <circle key={s.key} cx={x(0)} cy={y(Number(data[0][s.key] ?? 0))} r={4} fill={s.color} stroke="var(--card)" strokeWidth={2} />
        ))}
        {hover !== null && (
          <g>
            <line x1={x(hover)} x2={x(hover)} y1={pad.t} y2={pad.t + ih} stroke="var(--ink-3)" strokeDasharray="3 3" />
            {series.map((s) => (
              <circle key={s.key} cx={x(hover)} cy={y(Number(data[hover][s.key] ?? 0))} r={4} fill={s.color} stroke="var(--card)" strokeWidth={2} />
            ))}
          </g>
        )}
      </svg>
      {hover !== null && (
        <div className="pointer-events-none absolute top-1 z-10 rounded-md border border-rule bg-card px-2.5 py-1.5 text-[12px] shadow-md"
          style={{ left: Math.min(Math.max(x(hover) + 10, 0), width - 150) }}>
          <div className="font-medium">{label(data[hover][timeKey])}</div>
          {series.map((s) => (
            <div key={s.key} className="tabular flex items-center gap-2">
              <span className="h-2 w-2 rounded-full" style={{ background: s.color }} />
              <span className="text-ink-2">{s.label}</span>
              <span className="ml-auto pl-3 font-semibold">{Number(data[hover][s.key] ?? 0)}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export function Legend({ series }: { series: Series[] }) {
  if (series.length < 2) return null;
  return (
    <div className="flex flex-wrap gap-4 text-[12px] text-ink-2">
      {series.map((s) => (
        <span key={s.key} className="flex items-center gap-1.5">
          <span className="h-0.5 w-3.5 rounded-full" style={{ background: s.color }} />
          {s.label}
        </span>
      ))}
    </div>
  );
}

/** Ranked horizontal bars: one series, value text in ink, bar in series-1. */
export function BarList({
  rows, valueLabel = "", format = (v: number) => String(Math.round(v)), empty = "No data in this range yet.",
}: { rows: { label: React.ReactNode; value: number; sub?: React.ReactNode; title?: string }[]; valueLabel?: string; format?: (v: number) => string; empty?: string }) {
  if (!rows.length) return <p className="py-6 text-center text-[13px] text-ink-3">{empty}</p>;
  const max = Math.max(...rows.map((r) => r.value), 1);
  return (
    <ul className="space-y-1.5">
      {rows.map((r, i) => (
        <li key={i} className="group relative" title={r.title ?? `${typeof r.label === "string" ? r.label : ""}: ${format(r.value)} ${valueLabel}`}>
          <div className="relative flex items-center justify-between gap-3 py-1 text-[13px]">
            <span className="absolute inset-y-0 left-0 rounded-[4px] bg-series-1/15 transition-colors group-hover:bg-series-1/25"
              style={{ width: `${(r.value / max) * 100}%` }} aria-hidden />
            <span className="relative min-w-0 truncate pl-2">{r.label}{r.sub && <span className="ml-2 text-ink-3">{r.sub}</span>}</span>
            <span className="tabular relative shrink-0 pr-1 font-semibold">{format(r.value)}</span>
          </div>
        </li>
      ))}
    </ul>
  );
}

/** Vertical columns over a discrete axis (hour of day, card position, scroll depth). */
export function Columns({
  data, height = 140, format = (v: number) => String(Math.round(v)), unit = "",
}: { data: { label: string; value: number }[]; height?: number; format?: (v: number) => string; unit?: string }) {
  const [hover, setHover] = useState<number | null>(null);
  if (!data.length || data.every((d) => !d.value)) return <Empty height={height} />;
  const max = Math.max(...data.map((d) => d.value), 1);
  return (
    <div className="relative">
      <div className="flex items-end gap-[2px]" style={{ height }} onMouseLeave={() => setHover(null)}>
        {data.map((d, i) => (
          <div key={i} className="flex h-full flex-1 cursor-default items-end" onMouseEnter={() => setHover(i)}>
            <div className={`w-full rounded-t-[4px] ${hover === i ? "bg-series-1" : "bg-series-1/70"}`}
              style={{ height: `${Math.max((d.value / max) * 100, d.value ? 2 : 0)}%` }} />
          </div>
        ))}
      </div>
      <div className="mt-1 flex gap-[2px] text-[10px] text-ink-3">
        {data.map((d, i) => (
          <span key={i} className="flex-1 truncate text-center">{data.length > 12 && i % 3 ? "" : d.label}</span>
        ))}
      </div>
      {hover !== null && (
        <div className="pointer-events-none absolute -top-2 left-1/2 -translate-x-1/2 rounded-md border border-rule bg-card px-2 py-1 text-[12px] shadow">
          <span className="text-ink-2">{data[hover].label}: </span>
          <span className="tabular font-semibold">{format(data[hover].value)} {unit}</span>
        </div>
      )}
    </div>
  );
}

export function Empty({ height = 160, text = "No data in this range yet." }: { height?: number; text?: string }) {
  return (
    <div className="grid place-items-center rounded-md border border-dashed border-rule text-[13px] text-ink-3" style={{ height }}>
      {text}
    </div>
  );
}
