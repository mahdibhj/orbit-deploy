"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, ArrowRight, ArrowUpRight, CheckCircle2, GitCompareArrows, ShieldCheck } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { ConfirmDialog, Dialog } from "@/components/ui/dialog";
import { Callout, Skeleton } from "@/components/ui/feedback";
import { Select } from "@/components/ui/form";
import { Badge } from "@/components/ui/status";
import { api, RequestError } from "@/lib/api/browser";
import type { Deployment, Environment, PromotionPreview } from "@/lib/api/types";
import { useMe } from "@/lib/hooks";
import { shortSha, timeAgo } from "@/lib/format";
import { toast } from "@/lib/toast";

/** On a target environment (production): put the version tested on another environment (staging) live here. */
export function PromoteCard({ env, environments }: { env: Environment; environments: Environment[] }) {
  const router = useRouter();
  const client = useQueryClient();
  const me = useMe();
  const [source, setSource] = useState<number | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [blocked, setBlocked] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const preview = useQuery({
    queryKey: ["promotion", env.id, source],
    queryFn: () => api.get<PromotionPreview>(`environments/${env.id}/promotion`, source ? { source } : {}),
    refetchInterval: 20_000,
  });

  const plan = preview.data?.plan;
  const sources = preview.data?.sources ?? [];
  const isAdmin = me.data?.role === "admin" || me.data?.role === "owner";
  const allowed = me.data && me.data.role !== "viewer" && (env.kind !== "production" || isAdmin);
  const busy = env.status === "deploying" || env.status === "waiting";

  if (preview.isLoading) return <Card><CardBody><Skeleton className="h-24" /></CardBody></Card>;
  if (!plan) {
    // Nothing tested elsewhere yet: point a staging environment at the place it will be promoted to.
    const production = environments.find((e) => e.kind === "production" && e.id !== env.id);
    if (env.kind === "production" || !production || !env.current) return null;
    return (
      <Card>
        <CardHeader title="Ready for production?" icon={<ShieldCheck className="h-4 w-4" />} />
        <CardBody className="space-y-2 text-sm text-muted-foreground">
          <p>Once this version looks right here, promote it: {production.name} gets this exact commit, with its own variables and data.</p>
          <Link href={`/projects/${env.project}?env=${production.id}`} className="inline-flex items-center gap-1 font-medium text-primary hover:underline">
            Open {production.name} <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </CardBody>
      </Card>
    );
  }

  const promote = async (force = false) => {
    setLoading(true);
    try {
      const d = await api.post<Deployment>(`environments/${env.id}/promote`, { source: plan.source.id, confirm: env.slug, force });
      client.invalidateQueries({ queryKey: ["project"] });
      toast.success(`Promotion started: ${env.name} #${d.number}`);
      router.push(`/deployments/${d.id}`);
    } catch (e) {
      if (e instanceof RequestError && e.code === "preflight_failed") setBlocked(e.message);
      else toast.error(e instanceof Error ? e.message : "Could not promote.");
    } finally {
      setLoading(false);
      setConfirming(false);
    }
  };

  const steps = [
    plan.backup_first && `back up ${env.name}`,
    "build",
    plan.tests && "run the tests",
    "start it",
    "check that it answers",
    plan.reference && `load reference data ${plan.reference.version}`,
  ].filter(Boolean) as string[];

  return (
    <Card>
      <CardHeader
        title="Promote a tested version"
        icon={<ShieldCheck className="h-4 w-4" />}
        description={`Put live on ${env.name} the exact commit running on another environment.`}
      />
      <CardBody className="space-y-4 text-sm">
        {sources.length > 1 && (
          <Select value={String(plan.source.id)} onChange={(e) => setSource(Number(e.target.value))} aria-label="Promote from">
            {sources.map((s) => <option key={s.id} value={s.id}>From {s.name} ({shortSha(s.commit_sha)})</option>)}
          </Select>
        )}

        <div className="grid grid-cols-[1fr_auto_1fr] items-center gap-2 rounded-lg border border-border p-3">
          <div className="min-w-0">
            <div className="text-xs text-muted-foreground">{plan.source.name}</div>
            <Link href={`/deployments/${plan.version.id}`} className="font-mono hover:underline">{shortSha(plan.version.commit_sha)}</Link>
            <div className="truncate text-xs text-muted-foreground" title={plan.version.commit_message}>{plan.version.commit_message || `#${plan.version.number}`}</div>
            <div className="text-xs text-muted-foreground">tested {timeAgo(plan.version.finished_at)}</div>
          </div>
          <ArrowRight className="h-4 w-4 text-muted-foreground" />
          <div className="min-w-0">
            <div className="text-xs text-muted-foreground">{env.name} now</div>
            {plan.live ? (
              <>
                <Link href={`/deployments/${plan.live.id}`} className="font-mono hover:underline">{shortSha(plan.live.commit_sha)}</Link>
                <div className="truncate text-xs text-muted-foreground" title={plan.live.commit_message}>{plan.live.commit_message || `#${plan.live.number}`}</div>
              </>
            ) : (
              <div className="text-muted-foreground">nothing yet</div>
            )}
          </div>
        </div>

        {plan.same_version ? (
          <div className="flex items-center gap-2 text-success"><CheckCircle2 className="h-4 w-4" /> {env.name} already runs this version.</div>
        ) : (
          plan.compare_url && (
            <a href={plan.compare_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1.5 text-primary hover:underline">
              <GitCompareArrows className="h-4 w-4" /> See what changes <ArrowUpRight className="h-3 w-3" />
            </a>
          )
        )}

        {plan.warnings.map((w) => (
          <div key={w.code} className="flex gap-2.5">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-warning" />
            <div className="min-w-0">
              <div>{w.title}</div>
              <div className="mt-0.5 break-words text-xs text-muted-foreground">{w.detail}</div>
            </div>
          </div>
        ))}

        <p className="text-xs text-muted-foreground">
          Only the code moves: {env.name} keeps its own variables, database and files. Orbit will {steps.join(", ")}
          {plan.rollback_on_failure ? ", and roll back on its own if the new version does not answer." : "."}
        </p>

        <Button className="w-full" onClick={() => setConfirming(true)} disabled={!allowed || busy || plan.same_version} loading={loading}>
          <ShieldCheck className="h-4 w-4" /> {busy ? `${env.name} is deploying…` : `Promote to ${env.name}`}
        </Button>
        {me.data && !allowed && <p className="text-xs text-muted-foreground">Only an admin can promote to production.</p>}
      </CardBody>

      <ConfirmDialog
        open={confirming}
        onClose={() => setConfirming(false)}
        onConfirm={() => promote()}
        title={`Promote ${shortSha(plan.version.commit_sha)} to ${env.name}?`}
        confirmText={env.slug}
        actionLabel={`Promote to ${env.name}`}
        loading={loading}
        tone={env.kind === "production" ? "danger" : "primary"}
      >
        <p>
          The version tested on <span className="text-foreground">{plan.source.name}</span> replaces{" "}
          {plan.live ? <span className="font-mono text-foreground">{shortSha(plan.live.commit_sha)}</span> : "nothing"} on{" "}
          <span className="text-foreground">{env.domain || env.name}</span>.
        </p>
        {plan.warnings.length > 0 && <Badge tone="warning">{plan.warnings.length} thing{plan.warnings.length > 1 ? "s" : ""} to look at above</Badge>}
      </ConfirmDialog>

      <Dialog
        open={blocked !== null}
        onClose={() => setBlocked(null)}
        title="Not ready to promote yet"
        footer={
          <>
            <Button variant="ghost" onClick={() => setBlocked(null)}>OK, I’ll fix it</Button>
            <Button variant="danger-soft" onClick={() => { setBlocked(null); promote(true); }}>Promote anyway</Button>
          </>
        }
      >
        <Callout tone="warning"><span className="whitespace-pre-line">{blocked}</span></Callout>
      </Dialog>
    </Card>
  );
}
