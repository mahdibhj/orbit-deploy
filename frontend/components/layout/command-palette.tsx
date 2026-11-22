"use client";

import { useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Activity, Box, CloudCog, DatabaseBackup, FolderGit2, LayoutDashboard, Plus, Rocket, Search, Server, Settings } from "lucide-react";
import { useProjects, useServers } from "@/lib/hooks";
import { cn } from "@/components/ui/cn";
import { Kbd } from "@/components/ui/feedback";

type Item = { id: string; label: string; hint?: string; icon: React.ReactNode; href: string; group: string };

export function CommandPalette({ open, onClose }: { open: boolean; onClose: () => void }) {
  const router = useRouter();
  const [query, setQuery] = useState("");
  const [index, setIndex] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const projects = useProjects();
  const servers = useServers();

  const items = useMemo<Item[]>(() => {
    const base: Item[] = [
      { id: "new", label: "Launch a new project", hint: "Guided setup", icon: <Plus className="h-4 w-4" />, href: "/new", group: "Actions" },
      { id: "add-server", label: "Add a server", icon: <Server className="h-4 w-4" />, href: "/servers?add=1", group: "Actions" },
      { id: "connect", label: "Connect a cloud provider", icon: <CloudCog className="h-4 w-4" />, href: "/infrastructure?tab=providers&add=1", group: "Actions" },
      { id: "overview", label: "Overview", icon: <LayoutDashboard className="h-4 w-4" />, href: "/", group: "Go to" },
      { id: "projects", label: "Projects", icon: <FolderGit2 className="h-4 w-4" />, href: "/projects", group: "Go to" },
      { id: "servers", label: "Servers", icon: <Server className="h-4 w-4" />, href: "/servers", group: "Go to" },
      { id: "deployments", label: "Deployments", icon: <Rocket className="h-4 w-4" />, href: "/deployments", group: "Go to" },
      { id: "backups", label: "Backups", icon: <DatabaseBackup className="h-4 w-4" />, href: "/backups", group: "Go to" },
      { id: "infra", label: "Infrastructure", icon: <CloudCog className="h-4 w-4" />, href: "/infrastructure", group: "Go to" },
      { id: "activity", label: "Activity", icon: <Activity className="h-4 w-4" />, href: "/activity", group: "Go to" },
      { id: "settings", label: "Settings", icon: <Settings className="h-4 w-4" />, href: "/settings", group: "Go to" },
    ];
    for (const p of projects.data ?? []) base.push({ id: `p${p.id}`, label: p.name, hint: p.template_label, icon: <Box className="h-4 w-4" />, href: `/projects/${p.id}`, group: "Projects" });
    for (const s of servers.data ?? []) base.push({ id: `s${s.id}`, label: s.name, hint: s.ipv4 ?? s.provider_label, icon: <Server className="h-4 w-4" />, href: `/servers/${s.id}`, group: "Servers" });
    const q = query.trim().toLowerCase();
    return q ? base.filter((i) => `${i.label} ${i.hint ?? ""}`.toLowerCase().includes(q)) : base;
  }, [projects.data, servers.data, query]);

  useEffect(() => {
    if (open) {
      setQuery("");
      setIndex(0);
      setTimeout(() => input.current?.focus(), 10);
    }
  }, [open]);
  useEffect(() => setIndex(0), [query]);

  if (!open || typeof document === "undefined") return null;
  const go = (item?: Item) => {
    if (!item) return;
    onClose();
    router.push(item.href);
  };
  let lastGroup = "";
  return createPortal(
    <div className="fixed inset-0 z-50 flex items-start justify-center p-4 pt-[12vh]" onClick={onClose}>
      <div className="absolute inset-0 bg-black/40 backdrop-blur-[2px]" />
      <div className="relative w-full max-w-xl overflow-hidden rounded-2xl border border-border bg-elevated shadow-pop animate-rise" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center gap-3 border-b border-border px-4">
          <Search className="h-4 w-4 text-muted-foreground" />
          <input
            ref={input}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "ArrowDown") {
                e.preventDefault();
                setIndex((i) => Math.min(i + 1, items.length - 1));
              } else if (e.key === "ArrowUp") {
                e.preventDefault();
                setIndex((i) => Math.max(i - 1, 0));
              } else if (e.key === "Enter") go(items[index]);
              else if (e.key === "Escape") onClose();
            }}
            placeholder="Search projects, servers, actions…"
            className="h-12 flex-1 bg-transparent text-sm outline-none placeholder:text-muted-foreground"
          />
          <Kbd>Esc</Kbd>
        </div>
        <div className="max-h-[50vh] overflow-y-auto p-2">
          {items.length === 0 && <div className="px-3 py-8 text-center text-sm text-muted-foreground">Nothing matches “{query}”.</div>}
          {items.map((item, i) => {
            const header = item.group !== lastGroup ? item.group : null;
            lastGroup = item.group;
            return (
              <div key={item.id}>
                {header && <div className="px-3 pt-2 pb-1 text-[11px] font-medium uppercase tracking-wide text-muted-foreground">{header}</div>}
                <button
                  onMouseEnter={() => setIndex(i)}
                  onClick={() => go(item)}
                  className={cn("flex w-full items-center gap-3 rounded-lg px-3 py-2 text-left text-sm", i === index ? "bg-muted text-foreground" : "text-muted-foreground")}
                >
                  {item.icon}
                  <span className="flex-1 truncate text-foreground">{item.label}</span>
                  {item.hint && <span className="truncate text-xs text-muted-foreground">{item.hint}</span>}
                </button>
              </div>
            );
          })}
        </div>
      </div>
    </div>,
    document.body,
  );
}
