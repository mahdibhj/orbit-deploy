"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState } from "react";
import { ArrowUpRight, Ban, CheckCircle2, ChevronLeft, Circle, CircleSlash, GitCommitHorizontal, History, RotateCcw, XCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardBody } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/dialog";
import { Callout, PageLoader, Spinner } from "@/components/ui/feedback";
import { Badge, StatusBadge } from "@/components/ui/status";
import { cn } from "@/components/ui/cn";
import { api } from "@/lib/api/browser";
import type { Deployment, LogLine, Step } from "@/lib/api/types";
import { useAction, useDeployment, useMe } from "@/lib/hooks";
import { useLive } from "@/lib/live";
import { dateTime, duration, shortSha, timeAgo } from "@/lib/format";

const ACTIVE = ["waiting", "queued", "running"];

function StepIcon({ status }: { status: Step["status"] }) {
  if (status === "running") return <Spinner className="h-4 w-4 text-info" />;
  if (status === "succeeded") return <CheckCircle2 className="h-4 w-4 text-success" />;
  if (status === "failed") return <XCircle className="h-4 w-4 text-danger" />;
  if (status === "skipped") return <CircleSlash className="h-4 w-4 text-muted-foreground/50" />;
  return <Circle className="h-4 w-4 text-muted-foreground/40" />;
}

function stepDuration(s: Step) {
  if (!s.started_at) return "";
  const end = s.finished_at ? new Date(s.finished_at).getTime() : Date.now();
  return duration((end - new Date(s.started_at).getTime()) / 1000);
}

export default function DeploymentPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const client = useQueryClient();
  const me = useMe();
  const deployment = useDeployment(Number(id));
  const [lines, setLines] = useState<LogLine[]>([]);
  const [filter, setFilter] = useState<string | null>(null);
  const [follow, setFollow] = useState(true);
  const [confirm, setConfirm] = useState<"rollback" | "cancel" | null>(null);
  const last = useRef(0);
  const box = useRef<HTMLDivElement>(null);

  const pull = useCallback(async () => {
    const r = await api.get<{ lines: LogLine[]; status: string }>(`deployments/${id}/logs`, { after: last.current });
    if (r.lines.length) {
      last.current = r.lines[r.lines.length - 1].seq;
      setLines((prev) => [...prev, ...r.lines]);
    }
  }, [id]);

  const live = useLive<{ type: string; seq?: number; text?: string; step?: string; level?: LogLine["level"] }>(`/ws/deployments/${id}/`, (m) => {
    if (m.type === "line" && m.seq && m.seq > last.current) {
      last.current = m.seq;
      setLines((prev) => [...prev, { seq: m.seq!, step: m.step ?? "", text: m.text ?? "", level: m.level ?? "out" }]);
    } else if (m.type === "step" || m.type === "status") {
      client.invalidateQueries({ queryKey: ["deployment", Number(id)] });
    }
  });

  const active = deployment.data ? ACTIVE.includes(deployment.data.status) : true;
  useEffect(() => {
    pull();
  }, [pull]);
  useEffect(() => {
    if (live && !active) return;
    if (!active) {
      pull();
      return;
    }
    const t = setInterval(pull, live ? 8000 : 1200);
    return () => clearInterval(t);
  }, [active, live, pull]);
  useEffect(() => {
    if (follow && box.current) box.current.scrollTop = box.current.scrollHeight;
  }, [lines, follow]);

  const redeploy = useAction(() => api.post<Deployment>(`deployments/${id}/redeploy`), { onSuccess: (d) => router.push(`/deployments/${d.id}`) });
  const rollback = useAction(() => api.post<Deployment>(`deployments/${id}/rollback`), { onSuccess: (d) => router.push(`/deployments/${d.id}`) });
  const cancel = useAction(() => api.post(`deployments/${id}/cancel`), { success: "Cancelling after the current step", invalidate: [["deployment", Number(id)]], onSuccess: () => setConfirm(null) });

  if (deployment.isLoading || !deployment.data) return <PageLoader />;
  const d = deployment.data;
  const steps = d.steps ?? [];
  const canWrite = me.data && me.data.role !== "viewer";
  const shown = filter ? lines.filter((l) => l.step === filter) : lines;

  return (
    <div className="space-y-6">
      <div>
        <Link href={`/projects/${d.project_id}?env=${d.environment}`} className="mb-3 inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
          <ChevronLeft className="h-4 w-4" /> {d.project_name} · {d.environment_name}
        </Link>
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="flex items-center gap-3">
              <h1 className="text-2xl font-semibold tracking-tight">Deployment #{d.number}</h1>
              <StatusBadge status={d.status} />
              {d.is_current && <Badge tone="success">current</Badge>}
            </div>
            <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-muted-foreground">
              <span className="flex items-center gap-1.5"><GitCommitHorizontal className="h-4 w-4" /><span className="font-mono">{shortSha(d.commit_sha)}</span> {d.commit_message}</span>
              {d.promoted_from && (
                <Link href={`/deployments/${d.promoted_from.id}`} className="hover:text-foreground hover:underline">
                  tested on {d.promoted_from.environment_name} #{d.promoted_from.number}
                </Link>
              )}
              <span>{d.trigger_label}{d.created_by_name ? ` by ${d.created_by_name}` : d.commit_author ? ` · ${d.commit_author}` : ""}</span>
              <span>{dateTime(d.created_at)}</span>
              {d.duration && <span>took {duration(d.duration)}</span>}
            </div>
          </div>
          {canWrite && (
            <div className="flex flex-wrap gap-2">
              {active && <Button variant="outline" onClick={() => setConfirm("cancel")}><Ban className="h-4 w-4" /> Cancel</Button>}
              {!active && d.domain && d.status === "succeeded" && (
                <a href={`https://${d.domain}`} target="_blank" rel="noreferrer"><Button variant="outline">Visit <ArrowUpRight className="h-4 w-4" /></Button></a>
              )}
              {!active && d.status === "succeeded" && !d.is_current && <Button variant="outline" onClick={() => setConfirm("rollback")}><History className="h-4 w-4" /> Roll back to this</Button>}
              {!active && <Button onClick={() => redeploy.mutate()} loading={redeploy.isPending}><RotateCcw className="h-4 w-4" /> Redeploy</Button>}
            </div>
          )}
        </div>
      </div>

      {d.status === "waiting" && <Callout tone="info" title="Waiting for the server">It is still being set up (Docker, firewall). The deployment starts on its own as soon as it is ready.</Callout>}
      {d.status === "rolled_back" && <Callout tone="warning" title="This version failed, so Orbit put the previous one back">{d.error}</Callout>}
      {d.status === "failed" && (
        <Callout tone="error" title="This deployment failed">
          <span className="whitespace-pre-wrap">{d.error}</span>
          {steps.find((s) => s.status === "failed")?.key !== "release" && " Your live version was not touched."}
        </Callout>
      )}
      {d.status === "succeeded" && d.domain && <Callout tone="success" title="It's live">Your app answers at <a className="font-medium text-success underline" href={`https://${d.domain}`} target="_blank" rel="noreferrer">https://{d.domain}</a>.</Callout>}

      <div className="grid gap-6 lg:grid-cols-[17rem_1fr]">
        <Card className="h-fit">
          <CardBody className="space-y-1 p-2">
            <button onClick={() => setFilter(null)} className={cn("w-full rounded-lg px-3 py-2 text-left text-sm", filter === null ? "bg-muted font-medium" : "text-muted-foreground hover:bg-muted/50")}>
              All output <span className="float-right text-xs tabular-nums text-muted-foreground">{lines.length}</span>
            </button>
            {steps.map((s) => (
              <button
                key={s.key}
                onClick={() => setFilter(filter === s.key ? null : s.key)}
                className={cn("flex w-full items-center gap-3 rounded-lg px-3 py-2 text-left text-sm transition-colors", filter === s.key ? "bg-muted" : "hover:bg-muted/50", s.status === "skipped" && "opacity-60")}
              >
                <StepIcon status={s.status} />
                <span className={cn("flex-1", s.status === "pending" && "text-muted-foreground")}>{s.name}</span>
                <span className="text-xs tabular-nums text-muted-foreground">{stepDuration(s)}</span>
              </button>
            ))}
          </CardBody>
        </Card>

        <div className="terminal flex min-h-[28rem] flex-col overflow-hidden rounded-xl border border-white/10">
          <div className="flex items-center justify-between border-b border-white/10 px-4 py-2 text-xs text-white/50">
            <span className="flex items-center gap-2">
              {active ? <><span className="h-2 w-2 rounded-full bg-sky-400 pulse-dot text-sky-400" /> {live ? "live" : "updating"}</> : `finished ${timeAgo(d.finished_at)}`}
              {d.server_name && <span>· {d.server_name}</span>}
            </span>
            <label className="flex cursor-pointer items-center gap-2">
              <input type="checkbox" checked={follow} onChange={(e) => setFollow(e.target.checked)} className="accent-sky-400" /> follow
            </label>
          </div>
          <div ref={box} className="flex-1 overflow-auto p-4 font-mono text-[12px] leading-relaxed" style={{ maxHeight: "36rem" }} onWheel={() => setFollow(false)}>
            {shown.map((l) => (
              <div
                key={l.seq}
                className={cn(
                  "whitespace-pre-wrap break-all",
                  l.level === "error" && "text-red-400",
                  l.level === "success" && "text-emerald-400",
                  l.level === "info" && "text-sky-300",
                )}
              >
                {l.text || " "}
              </div>
            ))}
            {shown.length === 0 && <div className="text-white/40">{active ? "Waiting for output…" : "No output for this step."}</div>}
          </div>
        </div>
      </div>

      <ConfirmDialog open={confirm === "rollback"} onClose={() => setConfirm(null)} onConfirm={() => rollback.mutate()} loading={rollback.isPending} title={`Put #${d.number} back online?`} actionLabel="Roll back" tone="primary">
        Orbit deploys commit <span className="font-mono text-foreground">{shortSha(d.commit_sha)}</span> again, with today’s variables. The database is not rolled back (restore a backup for that).
      </ConfirmDialog>
      <ConfirmDialog open={confirm === "cancel"} onClose={() => setConfirm(null)} onConfirm={() => cancel.mutate()} loading={cancel.isPending} title="Cancel this deployment?" actionLabel="Cancel deployment">
        The current step finishes, then Orbit stops. If the release has not started, your live version is untouched.
      </ConfirmDialog>
    </div>
  );
}
