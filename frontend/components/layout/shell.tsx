"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { Activity, CloudCog, DatabaseBackup, FolderGit2, LayoutDashboard, LogOut, Menu, Plus, Rocket, Search, Server, Settings, X } from "lucide-react";
import { session } from "@/lib/api/browser";
import type { User } from "@/lib/api/types";
import { useServers } from "@/lib/hooks";
import { cn } from "@/components/ui/cn";
import { Kbd } from "@/components/ui/feedback";
import { CommandPalette } from "./command-palette";
import { Wordmark } from "./logo";
import { ThemeToggle } from "./theme-toggle";

const NAV = [
  { href: "/", label: "Overview", icon: LayoutDashboard },
  { href: "/projects", label: "Projects", icon: FolderGit2 },
  { href: "/servers", label: "Servers", icon: Server },
  { href: "/deployments", label: "Deployments", icon: Rocket },
  { href: "/backups", label: "Backups", icon: DatabaseBackup },
  { href: "/infrastructure", label: "Infrastructure", icon: CloudCog },
  { href: "/activity", label: "Activity", icon: Activity },
];

function NavLinks({ onNavigate }: { onNavigate?: () => void }) {
  const pathname = usePathname();
  const servers = useServers();
  const troubled = (servers.data ?? []).some((s) => ["error", "unreachable"].includes(s.status));
  return (
    <nav className="space-y-0.5">
      {NAV.map(({ href, label, icon: Icon }) => {
        const active = href === "/" ? pathname === "/" : pathname.startsWith(href);
        return (
          <Link
            key={href}
            href={href}
            onClick={onNavigate}
            className={cn(
              "flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors",
              active ? "bg-muted text-foreground" : "text-muted-foreground hover:bg-muted/60 hover:text-foreground",
            )}
          >
            <Icon className={cn("h-4 w-4", active && "text-primary")} />
            {label}
            {href === "/servers" && troubled && <span className="ml-auto h-1.5 w-1.5 rounded-full bg-danger" />}
          </Link>
        );
      })}
    </nav>
  );
}

function UserBlock({ user }: { user: User }) {
  const router = useRouter();
  const initials = user.display_name.slice(0, 2).toUpperCase();
  return (
    <div className="flex items-center gap-3 rounded-xl border border-border bg-card p-2.5">
      <div className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-gradient-to-br from-primary to-sky-400 text-xs font-semibold text-white">{initials}</div>
      <Link href="/settings" className="min-w-0 flex-1">
        <div className="truncate text-sm font-medium">{user.display_name}</div>
        <div className="truncate text-xs capitalize text-muted-foreground">{user.role}</div>
      </Link>
      <button
        onClick={async () => {
          await session("logout").catch(() => null);
          router.push("/login");
          router.refresh();
        }}
        className="rounded-md p-1.5 text-muted-foreground hover:bg-muted hover:text-foreground"
        title="Sign out"
        aria-label="Sign out"
      >
        <LogOut className="h-4 w-4" />
      </button>
    </div>
  );
}

export function Shell({ user, children }: { user: User; children: ReactNode }) {
  const [palette, setPalette] = useState(false);
  const [drawer, setDrawer] = useState(false);
  const pathname = usePathname();

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPalette((p) => !p);
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);
  useEffect(() => setDrawer(false), [pathname]);

  const sidebar = (
    <div className="flex h-full flex-col gap-5 p-4">
      <div className="flex items-center justify-between px-1">
        <Link href="/">
          <Wordmark />
        </Link>
        <ThemeToggle />
      </div>
      <button
        onClick={() => setPalette(true)}
        className="flex items-center gap-2 rounded-lg border border-border bg-card px-3 py-2 text-sm text-muted-foreground transition-colors hover:border-input hover:text-foreground"
      >
        <Search className="h-4 w-4" />
        <span className="flex-1 text-left">Search…</span>
        <Kbd>Ctrl K</Kbd>
      </button>
      {user.role !== "viewer" && (
        <Link href="/new" className="flex items-center justify-center gap-2 rounded-lg bg-primary px-3 py-2 text-sm font-medium text-primary-foreground transition-colors hover:bg-primary-hover">
          <Plus className="h-4 w-4" /> New project
        </Link>
      )}
      <NavLinks onNavigate={() => setDrawer(false)} />
      <div className="mt-auto space-y-2">
        <Link
          href="/settings"
          className={cn("flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium", pathname.startsWith("/settings") ? "bg-muted text-foreground" : "text-muted-foreground hover:bg-muted/60 hover:text-foreground")}
        >
          <Settings className="h-4 w-4" /> Settings
        </Link>
        <UserBlock user={user} />
      </div>
    </div>
  );

  return (
    <div className="min-h-dvh">
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-64 border-r border-border bg-subtle lg:block">{sidebar}</aside>
      <header className="sticky top-0 z-30 flex h-14 items-center justify-between border-b border-border bg-background/85 px-4 backdrop-blur lg:hidden">
        <button onClick={() => setDrawer(true)} className="rounded-md p-1.5 text-muted-foreground hover:bg-muted" aria-label="Menu">
          <Menu className="h-5 w-5" />
        </button>
        <Link href="/">
          <Wordmark />
        </Link>
        <button onClick={() => setPalette(true)} className="rounded-md p-1.5 text-muted-foreground hover:bg-muted" aria-label="Search">
          <Search className="h-5 w-5" />
        </button>
      </header>
      {drawer && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-black/50" onClick={() => setDrawer(false)} />
          <aside className="absolute inset-y-0 left-0 w-72 border-r border-border bg-subtle animate-rise">
            <button onClick={() => setDrawer(false)} className="absolute top-4 right-4 rounded-md p-1 text-muted-foreground hover:bg-muted" aria-label="Close menu">
              <X className="h-4 w-4" />
            </button>
            {sidebar}
          </aside>
        </div>
      )}
      <main className="lg:pl-64">
        <div className="mx-auto max-w-6xl px-4 py-6 sm:px-6 lg:px-10 lg:py-10">{children}</div>
      </main>
      <CommandPalette open={palette} onClose={() => setPalette(false)} />
    </div>
  );
}
