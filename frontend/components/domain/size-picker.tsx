"use client";

import { useState } from "react";
import { Check, Cpu, HardDrive, MemoryStick, SlidersHorizontal, Sparkles } from "lucide-react";
import type { Region, Size } from "@/lib/api/types";
import { money } from "@/lib/format";
import { ChoiceCard } from "@/components/ui/form";
import { Skeleton } from "@/components/ui/feedback";
import { Badge } from "@/components/ui/status";
import { cn } from "@/components/ui/cn";

const TIERS = {
  starter: { label: "Starter", text: "A side project or a first launch." },
  recommended: { label: "Recommended", text: "Comfortable for a Django + Next.js app in production." },
  performance: { label: "Performance", text: "Busy workers, image processing, more traffic." },
} as const;

const FLAG: Record<string, string> = { DE: "🇩🇪", FI: "🇫🇮", US: "🇺🇸", SG: "🇸🇬", FR: "🇫🇷", GB: "🇬🇧", IE: "🇮🇪", NL: "🇳🇱", CA: "🇨🇦", IN: "🇮🇳", JP: "🇯🇵", AU: "🇦🇺", SE: "🇸🇪", BR: "🇧🇷" };

export function RegionPicker({ regions, value, onChange, loading }: { regions: Region[]; value: string; onChange: (id: string) => void; loading?: boolean }) {
  if (loading) return <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-16" />)}</div>;
  return (
    <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
      {regions.map((r) => (
        <ChoiceCard key={r.id} selected={value === r.id} onClick={() => onChange(r.id)} className="p-3">
          <div className="flex items-center gap-2">
            <span className="text-lg">{FLAG[r.country] ?? "🌍"}</span>
            <div className="min-w-0">
              <div className="truncate text-sm font-medium">{r.city || r.name}</div>
              <div className="truncate font-mono text-[11px] text-muted-foreground">{r.id}</div>
            </div>
          </div>
        </ChoiceCard>
      ))}
    </div>
  );
}

function Specs({ s }: { s: Size }) {
  return (
    <div className="flex flex-wrap gap-x-3 gap-y-1 text-xs text-muted-foreground">
      <span className="flex items-center gap-1"><Cpu className="h-3.5 w-3.5" /> {s.vcpus} vCPU</span>
      <span className="flex items-center gap-1"><MemoryStick className="h-3.5 w-3.5" /> {s.memory_gb} GB</span>
      <span className="flex items-center gap-1"><HardDrive className="h-3.5 w-3.5" /> {s.disk_gb} GB</span>
    </div>
  );
}

export function SizePicker({ sizes, value, onChange, loading, minDisk = 0 }: { sizes: Size[]; value: string; onChange: (id: string) => void; loading?: boolean; minDisk?: number }) {
  const [all, setAll] = useState(false);
  if (loading) return <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-36" />)}</div>;
  const tiered = (["starter", "recommended", "performance"] as const).map((t) => sizes.find((s) => s.tier === t)).filter(Boolean) as Size[];
  // "Other": any size outside the three suggestions, picked from the full list.
  const other = tiered.some((s) => s.id === value) ? undefined : sizes.find((s) => s.id === value);
  const showTable = all || Boolean(other);
  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {tiered.map((s) => {
          const tier = TIERS[s.tier as keyof typeof TIERS];
          return (
            <ChoiceCard key={s.id} selected={value === s.id} onClick={() => onChange(s.id)} disabled={s.disk_gb < minDisk}>
              {s.tier === "recommended" && (
                <Badge tone="primary" className="absolute -top-2.5 right-3">
                  <Sparkles className="h-3 w-3" /> Best for most
                </Badge>
              )}
              <div className="text-sm font-semibold">{tier.label}</div>
              <div className="mt-0.5 text-xs text-muted-foreground">{tier.text}</div>
              <div className="mt-3 text-xl font-semibold tabular-nums">
                {money(s.price_monthly, "")}
                {s.price_monthly > 0 && <span className="text-xs font-normal text-muted-foreground"> /month</span>}
              </div>
              <div className="mt-2"><Specs s={s} /></div>
              <div className="mt-2 font-mono text-[11px] text-muted-foreground">{s.id}{s.note ? ` · ${s.note}` : ""}</div>
            </ChoiceCard>
          );
        })}
        <ChoiceCard selected={Boolean(other)} onClick={() => setAll(true)}>
          <div className="flex items-center gap-1.5 text-sm font-semibold">
            <SlidersHorizontal className="h-3.5 w-3.5" /> Other
          </div>
          {other ? (
            <>
              <div className="mt-0.5 text-xs text-muted-foreground">Your pick from the full list.</div>
              <div className="mt-3 text-xl font-semibold tabular-nums">
                {money(other.price_monthly, "")}
                {other.price_monthly > 0 && <span className="text-xs font-normal text-muted-foreground"> /month</span>}
              </div>
              <div className="mt-2"><Specs s={other} /></div>
              <div className="mt-2 font-mono text-[11px] text-muted-foreground">{other.id}{other.note ? ` · ${other.note}` : ""}</div>
            </>
          ) : (
            <div className="mt-0.5 text-xs text-muted-foreground">Choose any of the {sizes.length} sizes in the list below.</div>
          )}
        </ChoiceCard>
      </div>
      {!other && (
        <button type="button" onClick={() => setAll(!all)} className="text-sm font-medium text-primary hover:underline">
          {all ? "Hide the other sizes" : `Show all ${sizes.length} sizes`}
        </button>
      )}
      {showTable && (
        <div className="overflow-hidden rounded-xl border border-border">
          <table className="w-full text-sm">
            <thead className="bg-subtle text-left text-xs text-muted-foreground">
              <tr>
                <th className="w-8 px-3 py-2" />
                <th className="px-4 py-2 font-medium">Size</th>
                <th className="px-4 py-2 font-medium">CPU</th>
                <th className="px-4 py-2 font-medium">Memory</th>
                <th className="px-4 py-2 font-medium">Disk</th>
                <th className="px-4 py-2 text-right font-medium">Per month</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {sizes.map((s) => (
                <tr
                  key={s.id}
                  onClick={() => s.disk_gb >= minDisk && onChange(s.id)}
                  aria-selected={value === s.id}
                  className={cn(
                    "cursor-pointer transition-colors hover:bg-muted/50",
                    value === s.id && "bg-primary-soft font-medium shadow-[inset_3px_0_0_var(--color-primary)]",
                    s.disk_gb < minDisk && "cursor-not-allowed opacity-40",
                  )}
                >
                  <td className="px-3 py-2">
                    <span className={cn("grid h-4 w-4 place-items-center rounded-full border", value === s.id ? "border-primary bg-primary text-white" : "border-border")}>
                      {value === s.id && <Check className="h-3 w-3" />}
                    </span>
                  </td>
                  <td className="px-4 py-2 font-mono text-xs">{s.id} {s.arch === "arm" && <Badge className="ml-1">ARM</Badge>}</td>
                  <td className="px-4 py-2">{s.vcpus}</td>
                  <td className="px-4 py-2">{s.memory_gb} GB</td>
                  <td className="px-4 py-2">{s.disk_gb} GB</td>
                  <td className="px-4 py-2 text-right tabular-nums">{money(s.price_monthly, "")}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
