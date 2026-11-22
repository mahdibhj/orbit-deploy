"use client";

import type { ReactNode } from "react";
import { cn } from "./cn";

export type TabItem = { id: string; label: ReactNode; icon?: ReactNode; count?: number; dot?: "danger" | "warning" };

export function Tabs({ items, value, onChange, className }: { items: TabItem[]; value: string; onChange: (id: string) => void; className?: string }) {
  return (
    <div className={cn("-mx-1 flex gap-1 overflow-x-auto border-b border-border px-1", className)} role="tablist">
      {items.map((item) => (
        <button
          key={item.id}
          role="tab"
          aria-selected={value === item.id}
          onClick={() => onChange(item.id)}
          className={cn(
            "relative flex shrink-0 items-center gap-2 px-3 py-2.5 text-sm font-medium transition-colors",
            value === item.id ? "text-foreground" : "text-muted-foreground hover:text-foreground",
          )}
        >
          {item.icon}
          {item.label}
          {item.count !== undefined && <span className="rounded-full bg-muted px-1.5 text-[11px] tabular-nums text-muted-foreground">{item.count}</span>}
          {item.dot && <span className={cn("h-1.5 w-1.5 rounded-full", item.dot === "danger" ? "bg-danger" : "bg-warning")} />}
          {value === item.id && <span className="absolute inset-x-2 -bottom-px h-0.5 rounded-full bg-primary" />}
        </button>
      ))}
    </div>
  );
}

export function Segmented<T extends string>({ options, value, onChange }: { options: { value: T; label: ReactNode }[]; value: T; onChange: (v: T) => void }) {
  return (
    <div className="inline-flex rounded-lg border border-border bg-muted p-0.5">
      {options.map((o) => (
        <button
          key={o.value}
          onClick={() => onChange(o.value)}
          className={cn("rounded-md px-2.5 py-1 text-xs font-medium transition-all", value === o.value ? "bg-card text-foreground shadow-soft" : "text-muted-foreground hover:text-foreground")}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}
