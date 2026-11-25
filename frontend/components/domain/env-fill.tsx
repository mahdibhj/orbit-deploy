"use client";

import { useMemo } from "react";
import { CheckCircle2, CircleDashed, KeyRound, Link2, PenLine, RefreshCw, Sparkles } from "lucide-react";
import type { FillRow } from "@/lib/api/types";
import { Input } from "@/components/ui/form";
import { Badge } from "@/components/ui/status";
import { cn } from "@/components/ui/cn";

const STATUS = {
  generated: { label: "Generated", tone: "success" as const, icon: Sparkles },
  derived: { label: "Filled", tone: "info" as const, icon: Link2 },
  kept: { label: "As in the file", tone: "neutral" as const, icon: CheckCircle2 },
  needs_input: { label: "Needs you", tone: "warning" as const, icon: PenLine },
  existing: { label: "Already set", tone: "neutral" as const, icon: CheckCircle2 },
  updated: { label: "Updated", tone: "success" as const, icon: RefreshCw },
};

/** The result of "paste your example env file": what Orbit generated, filled, kept, and what it still needs. */
export function EnvFillTable({ rows, onChange }: { rows: FillRow[]; onChange: (key: string, value: string) => void }) {
  const counts = useMemo(() => {
    const c = { generated: 0, derived: 0, kept: 0, needs_input: 0, existing: 0, updated: 0 };
    for (const r of rows) c[r.status] += 1;
    return c;
  }, [rows]);
  const missing = rows.filter((r) => r.status === "needs_input" && !r.value).length;
  const order = { needs_input: 0, updated: 1, generated: 2, derived: 3, kept: 4, existing: 5 };
  const sorted = [...rows].sort((a, b) => order[a.status] - order[b.status]);

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-2 text-xs">
        <Badge tone="success"><Sparkles className="h-3 w-3" /> {counts.generated} generated</Badge>
        <Badge tone="info"><Link2 className="h-3 w-3" /> {counts.derived} filled from your domain & account</Badge>
        {counts.updated > 0 && <Badge tone="success"><RefreshCw className="h-3 w-3" /> {counts.updated} updated from your file</Badge>}
        <Badge>{counts.kept + counts.existing} kept</Badge>
        {counts.needs_input > 0 && <Badge tone={missing ? "warning" : "success"}><PenLine className="h-3 w-3" /> {missing ? `${missing} need you` : "all filled"}</Badge>}
      </div>
      <div className="max-h-[28rem] divide-y divide-border overflow-y-auto rounded-xl border border-border">
        {sorted.map((row) => {
          const s = STATUS[row.status];
          const Icon = s.icon;
          const editable = row.status === "needs_input" || row.status === "kept";
          return (
            <div key={row.key} className={cn("grid gap-2 px-4 py-2.5 sm:grid-cols-[minmax(0,14rem)_1fr_auto] sm:items-center", row.status === "needs_input" && !row.value && "bg-warning-soft")}>
              <div className="flex min-w-0 items-center gap-2">
                {row.is_secret ? <KeyRound className="h-3.5 w-3.5 shrink-0 text-muted-foreground" /> : <CircleDashed className="h-3.5 w-3.5 shrink-0 text-muted-foreground/50" />}
                <span className="truncate font-mono text-xs font-medium">{row.key}</span>
              </div>
              <div className="min-w-0">
                {editable ? (
                  <Input
                    value={row.value ?? ""}
                    onChange={(e) => onChange(row.key, e.target.value)}
                    type={row.is_secret ? "password" : "text"}
                    placeholder={row.status === "needs_input" ? "Paste the value" : ""}
                    className="h-8 font-mono text-xs"
                    autoComplete="off"
                  />
                ) : (
                  <div className="truncate font-mono text-xs text-muted-foreground">{row.is_secret ? "••••••••••••" : row.value}</div>
                )}
                {row.hint && (row.status === "needs_input" || row.status === "derived" || row.status === "generated") && (
                  <div className="mt-1 text-[11px] text-muted-foreground">{row.hint}</div>
                )}
              </div>
              <Badge tone={s.tone} className="justify-self-start sm:justify-self-end"><Icon className="h-3 w-3" /> {s.label}</Badge>
            </div>
          );
        })}
      </div>
    </div>
  );
}
