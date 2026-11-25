"use client";

import Link from "next/link";
import { useQueryClient } from "@tanstack/react-query";
import { ArrowRight, CheckCircle2, Circle, CloudCog, DatabaseBackup, FolderGit2, Plus, Rocket, Server, Users, Wallet } from "lucide-react";
import { ActivityList, DeploymentRow, EnvironmentCard } from "@/components/domain/lists";
import { ButtonLink } from "@/components/ui/button";
import { Card, CardHeader, PageHeader, Stat } from "@/components/ui/card";
import { Callout, PageLoader } from "@/components/ui/feedback";
import { useLive } from "@/lib/live";
import { useMe, useOverview } from "@/lib/hooks";
import { money } from "@/lib/format";

function greeting() {
  const h = new Date().getHours();
  return h < 5 ? "Working late" : h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
}

const STEPS = [
  { key: "provider", title: "Connect a cloud", text: "Hetzner, DigitalOcean, AWS, OVHcloud, your own server, or the free demo.", href: "/infrastructure?tab=providers&add=1", icon: CloudCog },
  { key: "server", title: "Create a server", text: "Orbit installs Docker, a firewall and security updates for you.", href: "/servers?add=1", icon: Server },
  { key: "project", title: "Add your project", text: "Point Orbit at your Git repository. It fills your .env for you.", href: "/new", icon: FolderGit2 },
  { key: "deployed", title: "Deploy", text: "Build, test, release, health check, automatic rollback.", href: "/new", icon: Rocket },
  { key: "backups", title: "Back up off-site", text: "Nightly database + files to S3, Hetzner or Spaces storage.", href: "/infrastructure?tab=storage&add=1", icon: DatabaseBackup },
  { key: "team", title: "Invite your team", text: "Viewer, developer, admin: each sees what they need.", href: "/settings?tab=team", icon: Users },
] as const;

export default function OverviewPage() {
  const me = useMe();
  const overview = useOverview();
  const client = useQueryClient();
  useLive("/ws/activity/", () => client.invalidateQueries({ queryKey: ["overview"] }));

  if (overview.isLoading || !overview.data) return <PageLoader />;
  const o = overview.data;
  const done = STEPS.filter((s) => o.getting_started[s.key]).length;
  const fresh = !o.getting_started.project;

  return (
    <div className="space-y-8">
      <PageHeader
        eyebrow={new Date().toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" })}
        title={`${greeting()}${me.data ? `, ${me.data.display_name.split(" ")[0]}` : ""}`}
        description={fresh ? "Let's put your first app online. Every step explains itself." : `${o.counts.live} of ${o.counts.environments} environments live on ${o.counts.servers} server${o.counts.servers === 1 ? "" : "s"}.`}
        actions={
          <ButtonLink href="/new">
            <Plus className="h-4 w-4" /> New project
          </ButtonLink>
        }
      />

      {done < STEPS.length && (
        <Card className="overflow-hidden">
          <div className="flex items-center justify-between gap-4 border-b border-border px-5 py-4">
            <div>
              <h2 className="text-sm font-semibold">Getting started</h2>
              <p className="text-sm text-muted-foreground">{done} of {STEPS.length} done. Most people finish in under 15 minutes.</p>
            </div>
            <div className="hidden w-40 sm:block">
              <div className="h-1.5 overflow-hidden rounded-full bg-muted">
                <div className="h-full rounded-full bg-gradient-to-r from-primary to-sky-400 transition-all" style={{ width: `${(done / STEPS.length) * 100}%` }} />
              </div>
            </div>
          </div>
          <div className="grid divide-border sm:grid-cols-2 lg:grid-cols-3 [&>*]:border-border">
            {STEPS.map((s, i) => {
              const ok = o.getting_started[s.key];
              const Icon = s.icon;
              return (
                <Link key={s.key} href={s.href} className={`group flex gap-3 border-b p-5 transition-colors hover:bg-muted/40 sm:border-r ${ok ? "opacity-60" : ""}`}>
                  {ok ? <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-success" /> : <Circle className="mt-0.5 h-5 w-5 shrink-0 text-muted-foreground/50" />}
                  <div className="min-w-0">
                    <div className="flex items-center gap-2 text-sm font-medium">
                      <Icon className="h-4 w-4 text-muted-foreground" /> {i + 1}. {s.title}
                    </div>
                    <p className="mt-1 text-sm text-muted-foreground">{s.text}</p>
                    {!ok && <span className="mt-2 inline-flex items-center gap-1 text-xs font-medium text-primary opacity-0 transition-opacity group-hover:opacity-100">Start <ArrowRight className="h-3 w-3" /></span>}
                  </div>
                </Link>
              );
            })}
          </div>
        </Card>
      )}

      {o.warnings.length > 0 && (
        <div className="space-y-2">
          {o.warnings.map((w, i) => (
            <Callout
              key={i}
              tone={w.level === "error" ? "error" : "warning"}
              title={w.title}
              action={w.link && <ButtonLink href={w.link} size="sm" variant="outline">Fix</ButtonLink>}
            >
              {w.detail}
            </Callout>
          ))}
        </div>
      )}

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Stat label="Live" value={`${o.counts.live}/${o.counts.environments}`} hint="environments online" icon={<Rocket className="h-4 w-4" />} />
        <Stat label="Servers" value={`${o.counts.servers_ready}/${o.counts.servers}`} hint="ready" icon={<Server className="h-4 w-4" />} tone={o.counts.servers_ready < o.counts.servers ? "warning" : undefined} />
        <Stat
          label="Deploys · 7 days"
          value={o.counts.deployments_week}
          hint={o.counts.success_rate === null ? "none finished yet" : `${o.counts.success_rate}% succeeded`}
          icon={<Rocket className="h-4 w-4" />}
          tone={o.counts.success_rate !== null && o.counts.success_rate < 80 ? "warning" : undefined}
        />
        <Stat label="Monthly cost" value={money(o.monthly_cost, "")} hint="servers, as billed by your providers" icon={<Wallet className="h-4 w-4" />} />
      </div>

      {o.environments.length > 0 && (
        <section>
          <div className="mb-3 flex items-center justify-between">
            <h2 className="text-sm font-semibold">Environments</h2>
            <Link href="/projects" className="text-sm text-muted-foreground hover:text-foreground">All projects →</Link>
          </div>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {o.environments.map((env) => <EnvironmentCard key={env.id} env={env} />)}
          </div>
        </section>
      )}

      <div className="grid gap-6 lg:grid-cols-5">
        <Card className="lg:col-span-3">
          <CardHeader title="Recent deployments" action={<Link href="/deployments" className="text-sm text-muted-foreground hover:text-foreground">View all</Link>} />
          {o.recent_deployments.length === 0 ? (
            <div className="px-5 py-10 text-center text-sm text-muted-foreground">No deployment yet. Launch a project to see it here, live.</div>
          ) : (
            <div className="divide-y divide-border">{o.recent_deployments.map((d) => <DeploymentRow key={d.id} d={d} />)}</div>
          )}
        </Card>
        <Card className="lg:col-span-2">
          <CardHeader title="Activity" action={<Link href="/activity" className="text-sm text-muted-foreground hover:text-foreground">View all</Link>} />
          <div className="py-1">
            <ActivityList events={o.activity} compact />
          </div>
        </Card>
      </div>
    </div>
  );
}
