"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { CloudUpload, Database, DatabaseBackup, Download, FolderArchive, HardDrive, History, Play } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/dialog";
import { Callout, EmptyState, Skeleton } from "@/components/ui/feedback";
import { Field, Input, Select, Switch } from "@/components/ui/form";
import { Badge, StatusBadge } from "@/components/ui/status";
import { api } from "@/lib/api/browser";
import type { Backup, BackupPolicy, Environment } from "@/lib/api/types";
import { useAction, useBackups, useMe, usePolicy, useStorage } from "@/lib/hooks";
import { bytes, dateTime, describeCron, timeAgo } from "@/lib/format";

const SCHEDULES = ["15 3 * * *", "30 2 * * *", "0 */6 * * *", "0 * * * *", "0 3 * * 0"];

export function BackupList({ backups, env, canRestore }: { backups: Backup[]; env?: Environment; canRestore: boolean }) {
  const [restoring, setRestoring] = useState<Backup | null>(null);
  const restore = useAction((b: Backup) => api.post(`backups/${b.id}/restore`, { confirm: env?.slug ?? "" }), {
    success: "Restore started: a safety backup is taken first",
    invalidate: [["backups"]],
    onSuccess: () => setRestoring(null),
  });
  const download = async (b: Backup, name: string) => {
    const r = await api.post<{ url: string }>(`backups/${b.id}/download`, { file: name });
    window.open(r.url, "_blank", "noopener");
  };
  return (
    <>
      <div className="divide-y divide-border">
        {backups.map((b) => (
          <div key={b.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 px-5 py-3">
            <StatusBadge status={b.status === "running" ? "running" : b.status === "succeeded" ? "ready" : "failed"} label={b.status === "running" ? "Running" : b.status === "succeeded" ? "OK" : "Failed"} />
            <div className="min-w-0 flex-1">
              <div className="text-sm">
                {!env && <span className="font-medium">{b.environment_name} · </span>}
                {dateTime(b.started_at)} <span className="text-muted-foreground">· {b.trigger_label}</span>
              </div>
              <div className="mt-0.5 flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                {b.files.map((f) => (
                  <span key={f.name} className="inline-flex items-center gap-1">
                    {f.kind === "database" ? <Database className="h-3 w-3" /> : <FolderArchive className="h-3 w-3" />} {bytes(f.size)}
                    {f.remote_key && canRestore && (
                      <button onClick={() => download(b, f.name)} className="text-primary hover:underline" title="Download (link valid 15 minutes)"><Download className="h-3 w-3" /></button>
                    )}
                  </span>
                ))}
                {b.error && <span className="text-danger">{b.error.slice(0, 120)}</span>}
              </div>
            </div>
            {b.status === "succeeded" && (b.offsite ? <Badge tone="success"><CloudUpload className="h-3 w-3" /> off-site</Badge> : <Badge tone="warning"><HardDrive className="h-3 w-3" /> server only</Badge>)}
            {env && canRestore && b.status === "succeeded" && (
              <Button size="xs" variant="outline" onClick={() => setRestoring(b)}><History className="h-3 w-3" /> Restore</Button>
            )}
          </div>
        ))}
      </div>
      {env && (
        <ConfirmDialog
          open={restoring !== null}
          onClose={() => setRestoring(null)}
          onConfirm={() => restoring && restore.mutate(restoring)}
          loading={restore.isPending}
          title={`Restore ${env.name} to ${restoring ? dateTime(restoring.started_at) : ""}?`}
          confirmText={env.slug}
          actionLabel="Restore"
        >
          <p>The application stops for a moment, the database and files are replaced by this backup, then it starts again.</p>
          <p>Orbit first takes a <b className="text-foreground">safety backup</b> of the current data, so you can go back if needed.</p>
        </ConfirmDialog>
      )}
    </>
  );
}

export function BackupsTab({ env }: { env: Environment }) {
  const me = useMe();
  const policy = usePolicy(env.id);
  const storage = useStorage();
  const backups = useBackups({ environment: env.id });
  const [draft, setDraft] = useState<BackupPolicy | null>(null);
  useEffect(() => setDraft(policy.data ?? null), [policy.data]);
  const isAdmin = me.data?.role === "admin" || me.data?.role === "owner";

  const save = useAction((p: BackupPolicy) => api.patch(`environments/${env.id}/backup-policy`, p), { success: "Backup settings saved", invalidate: [["policy", env.id]] });
  const run = useAction(() => api.post(`environments/${env.id}/backups`), { success: "Backup started", invalidate: [["backups"]] });

  if (!draft || policy.isLoading) return <Skeleton className="h-64" />;
  const targets = storage.data?.targets ?? [];
  return (
    <div className="grid gap-6 lg:grid-cols-5">
      <div className="space-y-6 lg:col-span-3">
        {!draft.target && (
          <Callout tone="warning" title="These backups stay on the server" action={<Link href="/infrastructure?tab=storage&add=1" className="text-sm font-medium text-warning hover:underline">Add storage →</Link>}>
            A backup on the same disk as the data dies with it. Add off-site storage (S3, Hetzner, Spaces, R2): it takes two minutes.
          </Callout>
        )}
        <Card>
          <CardHeader
            title="Backups"
            icon={<DatabaseBackup className="h-4 w-4" />}
            description={draft.enabled ? `${describeCron(draft.schedule)} · next ${timeAgo(draft.next_run_at)}` : "Scheduled backups are off"}
            action={<Button size="sm" onClick={() => run.mutate()} loading={run.isPending} disabled={!env.current}><Play className="h-3.5 w-3.5" /> Back up now</Button>}
          />
          {backups.isLoading ? <Skeleton className="m-5 h-32" /> : (backups.data ?? []).length === 0 ? (
            <div className="p-5"><EmptyState icon={<DatabaseBackup className="h-5 w-5" />} title="No backup yet">{env.current ? "The first one runs tonight, or press Back up now." : "Backups start once the environment is deployed."}</EmptyState></div>
          ) : (
            <BackupList backups={backups.data!} env={env} canRestore={isAdmin} />
          )}
        </Card>
      </div>

      <Card className="h-fit lg:col-span-2">
        <CardHeader title="Settings" description="What is saved, when, and where." />
        <CardBody className="space-y-4">
          <Switch checked={draft.enabled} onChange={(enabled) => setDraft({ ...draft, enabled })} label="Scheduled backups" disabled={!isAdmin} />
          <Field label="When">
            <Select value={SCHEDULES.includes(draft.schedule) ? draft.schedule : "custom"} onChange={(e) => e.target.value !== "custom" && setDraft({ ...draft, schedule: e.target.value })} disabled={!isAdmin}>
              {SCHEDULES.map((s) => <option key={s} value={s}>{describeCron(s)}</option>)}
              {!SCHEDULES.includes(draft.schedule) && <option value="custom">{describeCron(draft.schedule)}</option>}
            </Select>
          </Field>
          <Field label="Off-site storage">
            <Select value={draft.target ?? ""} onChange={(e) => setDraft({ ...draft, target: e.target.value ? Number(e.target.value) : null })} disabled={!isAdmin}>
              <option value="">None: keep on the server only</option>
              {targets.map((t) => <option key={t.id} value={t.id}>{t.name} ({t.provider_label})</option>)}
            </Select>
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Keep off-site" hint="days">
              <Input type="number" min={1} value={draft.retention_days} onChange={(e) => setDraft({ ...draft, retention_days: Number(e.target.value) })} disabled={!isAdmin} />
            </Field>
            <Field label="Keep on server" hint="latest">
              <Input type="number" min={1} value={draft.keep_local} onChange={(e) => setDraft({ ...draft, keep_local: Number(e.target.value) })} disabled={!isAdmin} />
            </Field>
          </div>
          <div className="space-y-3 rounded-xl border border-border bg-subtle p-4">
            <Switch checked={draft.include_database} onChange={(include_database) => setDraft({ ...draft, include_database })} label="PostgreSQL database" description="pg_dump, gzipped, verified." disabled={!isAdmin} />
            {draft.include_database && (
              <div className="grid grid-cols-3 gap-2">
                <Field label="Service"><Input value={draft.db_service} onChange={(e) => setDraft({ ...draft, db_service: e.target.value })} className="font-mono text-xs" disabled={!isAdmin} /></Field>
                <Field label="User var"><Input value={draft.db_user_var} onChange={(e) => setDraft({ ...draft, db_user_var: e.target.value })} className="font-mono text-xs" disabled={!isAdmin} /></Field>
                <Field label="DB var"><Input value={draft.db_name_var} onChange={(e) => setDraft({ ...draft, db_name_var: e.target.value })} className="font-mono text-xs" disabled={!isAdmin} /></Field>
              </div>
            )}
            <Field label="Folders" hint="Relative to the project folder, comma-separated (uploads, media).">
              <Input value={draft.volume_paths.join(", ")} onChange={(e) => setDraft({ ...draft, volume_paths: e.target.value.split(",").map((s) => s.trim()).filter(Boolean) })} className="font-mono text-xs" disabled={!isAdmin} />
            </Field>
          </div>
          <Callout tone="info">Secrets such as FERNET_KEY are never inside backups. Keep an offline copy: encrypted files cannot be read without it.</Callout>
          {isAdmin && <Button className="w-full" onClick={() => save.mutate(draft)} loading={save.isPending}>Save settings</Button>}
        </CardBody>
      </Card>
    </div>
  );
}
