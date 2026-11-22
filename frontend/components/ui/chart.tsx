"use client";

import { useMemo, useState } from "react";
import { cn } from "./cn";

type Series = { key: string; label: string; color: string; values: number[] };

/**
 * A small, dependency-free area chart for 0–100 % series (CPU, memory, disk). Hover shows the values at that time.
 */
export function AreaChart({ series, times, height = 160, max = 100, unit = "%" }: { series: Series[]; times: string[]; height?: number; max?: number; unit?: string }) {
  const [hover, setHover] = useState<number | null>(null);
  const width = 600;
  const n = Math.max(times.length, 2);
  const x = (i: number) => (i / (n - 1)) * width;
  const y = (v: number) => height - (Math.min(v, max) / max) * (height - 8) - 4;

  const paths = useMemo(
    () =>
      series.map((s) => {
        if (s.values.length === 0) return { line: "", area: "" };
        const pts = s.values.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`);
        return { line: `M${pts.join(" L")}`, area: `M0,${height} L${pts.join(" L")} L${x(s.values.length - 1).toFixed(1)},${height} Z` };
      }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [series, height, n],
  );

  if (times.length === 0) {
    return <div className="grid place-items-center text-sm text-muted-foreground" style={{ height }}>No data yet: the first sample arrives within a minute.</div>;
  }
  return (
    <div className="relative">
      <svg
        viewBox={`0 0 ${width} ${height}`}
        preserveAspectRatio="none"
        className="w-full overflow-visible"
        style={{ height }}
        onMouseLeave={() => setHover(null)}
        onMouseMove={(e) => {
          const rect = e.currentTarget.getBoundingClientRect();
          setHover(Math.round(((e.clientX - rect.left) / rect.width) * (n - 1)));
        }}
      >
        {[25, 50, 75].map((g) => (
          <line key={g} x1={0} x2={width} y1={y(g)} y2={y(g)} stroke="hsl(var(--border))" strokeDasharray="3 4" vectorEffect="non-scaling-stroke" />
        ))}
        {series.map((s, i) => (
          <g key={s.key}>
            <path d={paths[i].area} fill={s.color} opacity={0.12} />
            <path d={paths[i].line} fill="none" stroke={s.color} strokeWidth={1.75} vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
          </g>
        ))}
        {hover !== null && hover >= 0 && hover < times.length && (
          <line x1={x(hover)} x2={x(hover)} y1={0} y2={height} stroke="hsl(var(--muted-foreground))" strokeOpacity={0.4} vectorEffect="non-scaling-stroke" />
        )}
      </svg>
      {hover !== null && hover >= 0 && hover < times.length && (
        <div
          className="pointer-events-none absolute top-1 z-10 rounded-lg border border-border bg-elevated px-2.5 py-1.5 text-xs shadow-pop"
          style={{ left: `clamp(0px, calc(${(hover / (n - 1)) * 100}% - 60px), calc(100% - 130px))` }}
        >
          <div className="mb-1 text-muted-foreground">{new Date(times[hover]).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" })}</div>
          {series.map((s) => (
            <div key={s.key} className="flex items-center gap-2">
              <span className="h-2 w-2 rounded-full" style={{ background: s.color }} />
              <span className="text-muted-foreground">{s.label}</span>
              <span className="ml-auto font-medium tabular-nums">{s.values[hover]?.toFixed(1)}{unit}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export function Sparkline({ values, className, color = "hsl(var(--primary))" }: { values: number[]; className?: string; color?: string }) {
  if (values.length < 2) return <div className={cn("h-8", className)} />;
  const max = Math.max(...values, 1);
  const pts = values.map((v, i) => `${((i / (values.length - 1)) * 100).toFixed(1)},${(30 - (v / max) * 28).toFixed(1)}`).join(" ");
  return (
    <svg viewBox="0 0 100 32" preserveAspectRatio="none" className={cn("h-8 w-full", className)}>
      <polyline points={pts} fill="none" stroke={color} strokeWidth={1.5} vectorEffect="non-scaling-stroke" />
    </svg>
  );
}

/** A labelled gauge: green, amber above 70 %, red above 90 %. */
export function Meter({ label, value, detail }: { label: string; value: number | null | undefined; detail?: string }) {
  const v = value ?? 0;
  const tone = v >= 90 ? "bg-danger" : v >= 70 ? "bg-warning" : "bg-success";
  return (
    <div>
      <div className="mb-1.5 flex items-baseline justify-between text-xs">
        <span className="font-medium text-muted-foreground">{label}</span>
        <span className="tabular-nums">
          {value === null || value === undefined ? "—" : `${v.toFixed(0)}%`}
          {detail && <span className="ml-1 text-muted-foreground">{detail}</span>}
        </span>
      </div>
      <div className="h-1.5 overflow-hidden rounded-full bg-muted">
        <div className={cn("h-full rounded-full transition-all duration-700", tone)} style={{ width: `${Math.min(100, v)}%` }} />
      </div>
    </div>
  );
}
