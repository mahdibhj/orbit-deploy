"use client";

import { useState } from "react";
import { BookCopy, KeyRound, Play, RefreshCw, Terminal } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { CodeBlock, CopyField } from "@/components/ui/code";
import { Callout, EmptyState, Skeleton } from "@/components/ui/feedback";
import { Switch } from "@/components/ui/form";
import { Badge, StatusBadge } from "@/components/ui/status";
import { api } from "@/lib/api/browser";
import type { Environment, Project, ReferenceSync } from "@/lib/api/types";
import { useAction, useMe, useReference, useReferenceSync } from "@/lib/hooks";
import { bytes, dateTime, timeAgo } from "@/lib/format";

const SYNC_LABEL: Record<string, string> = { queued: "Queued", running: "Applying", succeeded: "Applied", failed: "Failed", waiting: "Waits for a deploy" };

function SyncBadge({ sync }: { sync: ReferenceSync }) {
  const status = sync.status === "waiting" ? "pending" : sync.status;
  return <StatusBadge status={status} label={SYNC_LABEL[sync.status] ?? sync.status} />;
}

function SyncLog({ id }: { id: number }) {
  const detail = useReferenceSync(id);
  if (!detail.data) return <Skeleton className="h-24" />;
  return <CodeBlock code={detail.data.log || "(no output yet)"} maxHeight="18rem" />;
}

export function ReferenceTab({ project, env }: { project: Project; env: Environment }) {
  const me = useMe();
  const ref = useReference(project.id);
  const [open, setOpen] = useState<number | null>(null);
  const isAdmin = me.data?.role === "admin" || me.data?.role === "owner";
  const canSync = isAdmin || me.data?.role === "developer";

  const sync = useAction(() => api.post(`environments/${env.id}/reference/sync`, {}), { success: "Applying the latest reference data", invalidate: [["reference", project.id]] });
  const toggle = useAction((auto: boolean) => api.patch(`environments/${env.id}/reference`, { auto }), { invalidate: [["reference", project.id]] });
  const rotate = useAction(() => api.post(`projects/${project.id}/reference/rotate-token`), { success: "New push token: update ORBIT_REFERENCE_TOKEN", invalidate: [["reference", project.id]] });

  if (ref.isLoading || !ref.data) return <Skeleton className="h-64" />;
  const data = ref.data;
  if (!data.supported) {
    return (
      <EmptyState icon={<BookCopy className="h-5 w-5" />} title="Not available for this template">
        Reference data needs an application that can export and import it (the Django + Next.js template runs <code>manage.py import_reference_data /reference</code>, which your application provides).
      </EmptyState>
    );
  }
  const state = data.environments.find((e) => e.id === env.id);
  const latest = data.releases[0];
  const syncs = data.syncs.filter((s) => s.environment === env.id);

  return (
    <div className="grid gap-6 lg:grid-cols-5">
      <div className="space-y-6 lg:col-span-3">
        {!data.storage && (
          <Callout tone="warning" title="No object storage yet">Reference data travels through object storage. Add one in Infrastructure &gt; Storage (the backups&apos; one is fine).</Callout>
        )}
        <Card>
          <CardHeader
            title="Reference data"
            icon={<BookCopy className="h-4 w-4" />}
            description={state?.applied_version ? `${env.name} has ${state.applied_version}, applied ${timeAgo(state.applied_at)}` : `${env.name} has not received any yet`}
            action={canSync && (
              <Button size="sm" onClick={() => sync.mutate()} loading={sync.isPending} disabled={!latest || !state?.deployed}>
                <Play className="h-3.5 w-3.5" /> Apply latest
              </Button>
            )}
          />
          <CardBody className="space-y-4">
            <p className="text-sm text-muted-foreground">
              What the application needs to work and nobody&apos;s usage creates: the catalog, the platform&apos;s characters, shared places, price lists.
              Families, orders and every other usage data stay where they are, and each environment re-encrypts the files with its own key.
            </p>
            {latest && (
              <div className="flex flex-wrap items-center gap-2 text-sm">
                <span>Latest release <b className="font-mono">{latest.version}</b></span>
                <span className="text-muted-foreground">· {latest.rows} rows · {latest.files} files · {bytes(latest.size_bytes)} · {timeAgo(latest.created_at)}</span>
                {state?.up_to_date ? <Badge tone="success">up to date</Badge> : <Badge tone="warning">not applied here</Badge>}
              </div>
            )}
            <Switch
              checked={state?.auto ?? true}
              onChange={(auto) => toggle.mutate(auto)}
              disabled={!isAdmin}
              label="Apply automatically"
              description="Every push is applied at once, and a deployment brings this environment up to date if it is behind."
            />
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="History" icon={<RefreshCw className="h-4 w-4" />} description="Each time a release was applied to this environment." />
          {syncs.length === 0 ? (
            <div className="p-5"><EmptyState icon={<BookCopy className="h-5 w-5" />} title="Nothing applied yet">Push from the authoring machine (right), or press Apply latest.</EmptyState></div>
          ) : (
            <div className="divide-y divide-border">
              {syncs.map((s) => (
                <div key={s.id} className="px-5 py-3">
                  <button className="flex w-full flex-wrap items-center gap-x-4 gap-y-1 text-left" onClick={() => setOpen(open === s.id ? null : s.id)}>
                    <SyncBadge sync={s} />
                    <span className="font-mono text-sm">{s.version}</span>
                    <span className="text-xs text-muted-foreground">{dateTime(s.created_at)} · {s.trigger_label}</span>
                    {s.status === "succeeded" && (
                      <span className="text-xs text-muted-foreground">+{s.result.created ?? 0} · ~{s.result.updated ?? 0} · {s.result.files_written ?? 0} file(s)</span>
                    )}
                    {s.error && <span className="w-full text-xs text-danger">{s.error.slice(0, 200)}</span>}
                  </button>
                  {open === s.id && <div className="mt-3"><SyncLog id={s.id} /></div>}
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>

      <Card className="h-fit lg:col-span-2">
        <CardHeader title="Push from your machine" icon={<Terminal className="h-4 w-4" />} description="Where the catalog is authored." />
        <CardBody className="space-y-4">
          {isAdmin && data.token ? (
            <>
              <div className="space-y-1.5">
                <div className="text-xs font-medium text-muted-foreground">Add to the project&apos;s .env (never committed)</div>
                <CodeBlock code={`ORBIT_URL=${data.orbit_url}\nORBIT_REFERENCE_TOKEN=${data.token}`} />
              </div>
              <div className="space-y-1.5">
                <div className="text-xs font-medium text-muted-foreground">Then, after each change to the reference data</div>
                <CopyField value="python push_reference.py" />
              </div>
              <p className="text-xs text-muted-foreground">
                Copy <code>tools/push_reference.py</code> from Orbit into your project. It exports from your local Docker stack, uploads only the files storage does not have yet, publishes the release and waits until every
                environment has applied it.
              </p>
              <Button variant="outline" size="sm" onClick={() => rotate.mutate()} loading={rotate.isPending}><KeyRound className="h-3.5 w-3.5" /> Replace the token</Button>
            </>
          ) : (
            <Callout tone="info">An admin can see the push token here.</Callout>
          )}
          {data.storage && <p className="text-xs text-muted-foreground">Stored in {data.storage.name} (bucket {data.storage.bucket}).</p>}
        </CardBody>
      </Card>
    </div>
  );
}
