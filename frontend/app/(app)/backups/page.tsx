"use client";

import Link from "next/link";
import { CloudUpload, DatabaseBackup, HardDrive } from "lucide-react";
import { BackupList } from "@/components/project/backups-tab";
import { ButtonLink } from "@/components/ui/button";
import { Card, CardHeader, PageHeader, Stat } from "@/components/ui/card";
import { Callout, EmptyState, PageLoader } from "@/components/ui/feedback";
import { StatusDot } from "@/components/ui/status";
import { useBackups, useEnvironments, useMe, useStorage } from "@/lib/hooks";
import { bytes, timeAgo } from "@/lib/format";

export default function BackupsPage() {
  const backups = useBackups();
  const storage = useStorage();
  const environments = useEnvironments();
  const me = useMe();
  if (backups.isLoading || environments.isLoading) return <PageLoader />;
  const list = backups.data ?? [];
  const ok = list.filter((b) => b.status === "succeeded");
  const offsite = ok.filter((b) => b.offsite).length;
  const lastByEnv = new Map<number, (typeof list)[number]>();
  for (const b of ok) if (!lastByEnv.has(b.environment)) lastByEnv.set(b.environment, b);
  const noTarget = (storage.data?.targets ?? []).length === 0;

  return (
    <>
      <PageHeader title="Backups" description="Database dumps and data folders of every environment, verified and copied off-site." />
      {noTarget && (
        <Callout tone="warning" className="mb-6" title="No off-site storage yet" action={<ButtonLink size="sm" variant="outline" href="/infrastructure?tab=storage&add=1">Add storage</ButtonLink>}>
          Backups currently stay on the servers they protect. One S3-compatible bucket fixes that for every environment.
        </Callout>
      )}
      <div className="mb-6 grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Stat label="Backups kept" value={ok.length} icon={<DatabaseBackup className="h-4 w-4" />} />
        <Stat label="Off-site" value={`${ok.length ? Math.round((offsite / ok.length) * 100) : 0}%`} icon={<CloudUpload className="h-4 w-4" />} tone={offsite < ok.length ? "warning" : undefined} />
        <Stat label="Failed" value={list.filter((b) => b.status === "failed").length} tone={list.some((b) => b.status === "failed") ? "danger" : undefined} />
        <Stat label="Total size" value={bytes(ok.reduce((s, b) => s + b.size_bytes, 0))} icon={<HardDrive className="h-4 w-4" />} />
      </div>
      <Card className="mb-6">
        <CardHeader title="Per environment" description="When each one was last saved." />
        <div className="divide-y divide-border">
          {(environments.data ?? []).map((env) => {
            const last = lastByEnv.get(env.id);
            const age = last ? (Date.now() - new Date(last.started_at).getTime()) / 3_600_000 : Infinity;
            return (
              <Link key={env.id} href={`/projects/${env.project}?env=${env.id}&tab=backups`} className="flex items-center gap-3 px-5 py-3 text-sm hover:bg-muted/50">
                <StatusDot status={age < 30 ? "ready" : env.current ? "failed" : "new"} />
                <span className="font-medium">{env.project_name}</span>
                <span className="text-muted-foreground">{env.name}</span>
                <span className="ml-auto text-xs text-muted-foreground">{last ? `${timeAgo(last.started_at)} · ${bytes(last.size_bytes)}${last.offsite ? " · off-site" : " · server only"}` : env.current ? "never backed up" : "not deployed"}</span>
              </Link>
            );
          })}
        </div>
      </Card>
      {list.length === 0 ? (
        <EmptyState icon={<DatabaseBackup className="h-5 w-5" />} title="No backup yet">The first scheduled backup runs tonight at 03:15 UTC for every deployed environment.</EmptyState>
      ) : (
        <Card>
          <CardHeader title="Recent backups" />
          <BackupList backups={list} canRestore={me.data?.role === "admin" || me.data?.role === "owner"} />
        </Card>
      )}
    </>
  );
}
