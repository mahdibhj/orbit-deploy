"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ArrowUpRight, CheckCircle2, Globe, RefreshCw, RotateCw, Server as ServerIcon, XCircle, AlertTriangle } from "lucide-react";
import { DeploymentRow } from "@/components/domain/lists";
import { PromoteCard } from "@/components/project/promote-card";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader, Row } from "@/components/ui/card";
import { CopyField } from "@/components/ui/code";
import { Callout, Skeleton } from "@/components/ui/feedback";
import { Badge, StatusDot } from "@/components/ui/status";
import { api } from "@/lib/api/browser";
import type { Environment } from "@/lib/api/types";
import { useAction, useDeployments, usePreflight } from "@/lib/hooks";
import { shortSha, timeAgo } from "@/lib/format";

export function EnvOverview({ env, environments, onTab }: { env: Environment; environments: Environment[]; onTab: (tab: string) => void }) {
  const checks = usePreflight(env.id);
  const deployments = useDeployments({ environment: env.id, limit: 5 });
  const containers = useQuery({
    queryKey: ["containers", env.id],
    queryFn: () => api.get<{ service: string; name: string; state: string; status: string }[]>(`environments/${env.id}/containers`),
    enabled: Boolean(env.current) && env.server_status === "ready",
    refetchInterval: 20_000,
  });
  const dns = useAction(() => api.post<{ ok: boolean; detail: string }>(`environments/${env.id}/dns`), {
    success: (r) => (r.ok ? "DNS points to the server" : "DNS is not pointing to the server yet"),
    invalidate: [["project"], ["preflight", env.id]],
  });
  const restart = useAction((service: string) => api.post(`environments/${env.id}/restart`, { service }), { success: "Restarted", invalidate: [["containers", env.id]] });

  const failing = (checks.data ?? []).filter((c) => !c.ok);
  return (
    <div className="grid gap-6 lg:grid-cols-3">
      <div className="space-y-6 lg:col-span-2">
        {env.status === "failed" && env.last && (
          <Callout tone="error" title={`Deployment #${env.last.number} failed`} action={<Link href={`/deployments/${env.last.id}`} className="text-sm font-medium text-danger hover:underline">See why →</Link>}>
            {env.current ? "Your previous version is still online." : "Nothing is online yet for this environment."}
          </Callout>
        )}
        <Card>
          <CardHeader title="Where it runs" />
          <CardBody className="divide-y divide-border py-1">
            <Row label="Address">
              {env.domain ? (
                <a href={env.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 font-medium text-primary hover:underline">
                  {env.domain} <ArrowUpRight className="h-3.5 w-3.5" />
                </a>
              ) : (
                <span className="text-muted-foreground">No domain · <button className="text-primary hover:underline" onClick={() => onTab("settings")}>add one</button></span>
              )}
            </Row>
            <Row label="Server">
              {env.server ? (
                <Link href={`/servers/${env.server}`} className="inline-flex items-center gap-1.5 hover:underline">
                  <StatusDot status={env.server_status ?? "new"} /> {env.server_name} <span className="font-mono text-xs text-muted-foreground">{env.server_ip}</span>
                </Link>
              ) : (
                "—"
              )}
            </Row>
            <Row label="Live version">
              {env.current ? (
                <Link href={`/deployments/${env.current.id}`} className="hover:underline">
                  <span className="font-mono">{shortSha(env.current.commit_sha)}</span> <span className="text-muted-foreground">#{env.current.number} · {timeAgo(env.current.finished_at)}</span>
                </Link>
              ) : (
                <span className="text-muted-foreground">Not deployed yet</span>
              )}
            </Row>
            <Row label="Folder on the server" mono>{env.path}</Row>
          </CardBody>
        </Card>

        {env.domain && env.server_ip && (
          <Card>
            <CardHeader
              title="Domain & HTTPS"
              icon={<Globe className="h-4 w-4" />}
              description="HTTPS certificates are issued automatically (Let's Encrypt) once the domain points to the server."
              action={<Button size="sm" variant="outline" onClick={() => dns.mutate()} loading={dns.isPending}><RefreshCw className="h-3.5 w-3.5" /> Check DNS</Button>}
            />
            <CardBody className="space-y-3">
              <div className="grid gap-2 text-sm sm:grid-cols-[6rem_1fr_1fr]">
                <span className="text-xs text-muted-foreground">Type</span>
                <span className="text-xs text-muted-foreground">Name</span>
                <span className="text-xs text-muted-foreground">Value</span>
                <Badge className="w-fit">A</Badge>
                <CopyField value={env.domain} />
                <CopyField value={env.server_ip} />
              </div>
              {env.dns_ok !== null && (
                <div className={`flex items-center gap-2 text-sm ${env.dns_ok ? "text-success" : "text-warning"}`}>
                  {env.dns_ok ? <CheckCircle2 className="h-4 w-4" /> : <AlertTriangle className="h-4 w-4" />}
                  {env.dns_ok ? "DNS points to the server." : "Not pointing to the server yet (DNS changes can take up to an hour)."}
                  <span className="text-xs text-muted-foreground">checked {timeAgo(env.dns_checked_at)}</span>
                </div>
              )}
            </CardBody>
          </Card>
        )}

        <Card>
          <CardHeader title="Services" description={env.compose_project_name ? `Compose project “${env.compose_project_name}”` : "Discovered at the first deployment."} />
          <div className="divide-y divide-border">
            {env.services.map((s) => {
              const running = (containers.data ?? []).filter((c) => c.service === s.name);
              const state = running.length ? (running.every((c) => c.state === "running") ? "ready" : "error") : env.current ? "pending" : "new";
              return (
                <div key={s.name} className="flex items-center gap-3 px-5 py-2.5 text-sm">
                  <StatusDot status={state} />
                  <span className="font-medium">{s.name}</span>
                  <span className="hidden truncate font-mono text-xs text-muted-foreground sm:inline">{s.image}</span>
                  <span className="ml-auto flex items-center gap-2">
                    {s.replicas > 1 && <Badge tone="primary">×{s.replicas}</Badge>}
                    {s.stateful && <Badge>data</Badge>}
                    {running[0] && <span className="hidden text-xs text-muted-foreground md:inline">{running[0].status}</span>}
                    {env.current && (
                      <button onClick={() => restart.mutate(s.name)} className="rounded p-1 text-muted-foreground hover:bg-muted hover:text-foreground" title={`Restart ${s.name}`}>
                        <RotateCw className="h-3.5 w-3.5" />
                      </button>
                    )}
                  </span>
                </div>
              );
            })}
          </div>
        </Card>

        <Card>
          <CardHeader title="Latest deployments" action={<button onClick={() => onTab("deployments")} className="text-sm text-muted-foreground hover:text-foreground">All</button>} />
          {(deployments.data ?? []).length === 0 ? (
            <div className="px-5 py-8 text-center text-sm text-muted-foreground">No deployment yet.</div>
          ) : (
            <div className="divide-y divide-border">{deployments.data!.map((d) => <DeploymentRow key={d.id} d={d} showProject={false} />)}</div>
          )}
        </Card>
      </div>

      <div className="space-y-6">
        {environments.length > 1 && <PromoteCard env={env} environments={environments} />}
        <Card>
          <CardHeader title="Ready to deploy?" description={failing.length ? `${failing.length} item${failing.length > 1 ? "s" : ""} to look at` : "Everything checks out."} />
          <CardBody className="space-y-3">
            {checks.isLoading && [0, 1, 2].map((i) => <Skeleton key={i} className="h-8" />)}
            {(checks.data ?? []).map((c, i) => (
              <div key={i} className="flex gap-2.5 text-sm">
                {c.ok ? <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-success" /> : c.level === "error" ? <XCircle className="mt-0.5 h-4 w-4 shrink-0 text-danger" /> : <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-warning" />}
                <div className="min-w-0">
                  <div className={c.ok ? "text-muted-foreground" : ""}>{c.title}</div>
                  {!c.ok && c.detail && <div className="mt-0.5 text-xs text-muted-foreground">{c.detail}</div>}
                </div>
              </div>
            ))}
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="How it deploys" icon={<ServerIcon className="h-4 w-4" />} />
          <CardBody className="space-y-2 text-sm text-muted-foreground">
            <p>{{ orbit: `Every push to ${env.branch} deploys automatically.`, external: "GitHub Actions runs your tests, then asks Orbit to deploy.", manual: "Only when someone clicks Deploy." }[env.ci_mode]}</p>
            <p>{env.pre_deploy_backup ? "A backup is taken before every update." : "No backup before updates."} {env.rollback_on_failure ? "A failed release rolls back on its own." : ""}</p>
            <button className="text-sm font-medium text-primary hover:underline" onClick={() => onTab("ci")}>Set up CI/CD →</button>
          </CardBody>
        </Card>
      </div>
    </div>
  );
}
