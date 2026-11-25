"use client";

import Link from "next/link";
import { ArrowUpRight, GitCommitHorizontal, Globe, Rocket, Server as ServerIcon } from "lucide-react";
import type { ActivityEvent, Deployment, Environment } from "@/lib/api/types";
import { duration, shortSha, timeAgo } from "@/lib/format";
import { Card } from "@/components/ui/card";
import { cn } from "@/components/ui/cn";
import { StatusBadge, StatusDot } from "@/components/ui/status";

export function DeploymentRow({ d, showProject = true }: { d: Deployment; showProject?: boolean }) {
  return (
    <Link href={`/deployments/${d.id}`} className="group flex items-center gap-4 px-5 py-3 transition-colors hover:bg-muted/50">
      <StatusDot status={d.status} />
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2 text-sm">
          {showProject && <span className="font-medium">{d.project_name}</span>}
          <span className={cn(showProject ? "text-muted-foreground" : "font-medium")}>{d.environment_name}</span>
          <span className="text-muted-foreground">#{d.number}</span>
        </div>
        <div className="mt-0.5 flex items-center gap-1.5 truncate text-xs text-muted-foreground">
          <GitCommitHorizontal className="h-3.5 w-3.5 shrink-0" />
          <span className="font-mono">{shortSha(d.commit_sha)}</span>
          <span className="truncate">{d.commit_message || d.trigger_label}</span>
        </div>
      </div>
      <div className="hidden text-right text-xs text-muted-foreground sm:block">
        <div>{timeAgo(d.created_at)}</div>
        <div>{d.duration ? duration(d.duration) : d.created_by_name ?? d.trigger_label}</div>
      </div>
      <StatusBadge status={d.status} />
    </Link>
  );
}

export function EnvironmentCard({ env }: { env: Environment }) {
  return (
    <Card className="group relative flex flex-col p-5 transition-all hover:border-input hover:shadow-pop">
      <Link href={`/projects/${env.project}?env=${env.id}`} className="absolute inset-0" aria-label={`${env.project_name} ${env.name}`} />
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="truncate text-sm font-semibold">{env.project_name}</div>
          <div className="text-xs text-muted-foreground">{env.name} · {env.branch}</div>
        </div>
        <StatusBadge status={env.status} />
      </div>
      <div className="mt-4 space-y-1.5 text-xs text-muted-foreground">
        {env.domain ? (
          <a href={env.url} target="_blank" rel="noreferrer" className="relative z-10 flex items-center gap-1.5 hover:text-foreground">
            <Globe className="h-3.5 w-3.5" /> {env.domain} <ArrowUpRight className="h-3 w-3" />
          </a>
        ) : (
          <div className="flex items-center gap-1.5"><Globe className="h-3.5 w-3.5" /> No domain yet</div>
        )}
        <div className="flex items-center gap-1.5">
          <ServerIcon className="h-3.5 w-3.5" /> {env.server_name ?? "No server"} {env.server_ip && <span className="font-mono">{env.server_ip}</span>}
        </div>
        <div className="flex items-center gap-1.5">
          <Rocket className="h-3.5 w-3.5" />
          {env.current ? (
            <span>
              <span className="font-mono">{shortSha(env.current.commit_sha)}</span> live since {timeAgo(env.current.finished_at)}
            </span>
          ) : (
            "Never deployed"
          )}
        </div>
      </div>
    </Card>
  );
}

const levelColor = { info: "bg-muted-foreground/50", success: "bg-success", warning: "bg-warning", error: "bg-danger" } as const;

export function ActivityList({ events, compact }: { events: ActivityEvent[]; compact?: boolean }) {
  if (events.length === 0) return <div className="px-5 py-10 text-center text-sm text-muted-foreground">Nothing has happened yet.</div>;
  return (
    <ol className="relative">
      {events.map((e) => {
        const link = typeof e.metadata?.link === "string" ? e.metadata.link : null;
        const body = (
          <>
            <span className={cn("mt-1.5 h-2 w-2 shrink-0 rounded-full", levelColor[e.level])} />
            <div className="min-w-0 flex-1">
              <div className={cn("text-sm", compact && "line-clamp-2")}>{e.message}</div>
              <div className="mt-0.5 text-xs text-muted-foreground">
                {e.actor ? `${e.actor} · ` : ""}
                {timeAgo(e.created_at)}
              </div>
            </div>
          </>
        );
        return (
          <li key={e.id}>
            {link ? (
              <Link href={link} className="flex gap-3 px-5 py-2.5 transition-colors hover:bg-muted/50">{body}</Link>
            ) : (
              <div className="flex gap-3 px-5 py-2.5">{body}</div>
            )}
          </li>
        );
      })}
    </ol>
  );
}
