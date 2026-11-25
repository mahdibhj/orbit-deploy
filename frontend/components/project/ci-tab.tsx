"use client";

import { useState } from "react";
import { GitPullRequest, KeyRound, RefreshCw, Webhook, Workflow, Zap } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { CodeBlock, CopyField } from "@/components/ui/code";
import { ConfirmDialog } from "@/components/ui/dialog";
import { Callout, Skeleton } from "@/components/ui/feedback";
import { ChoiceCard } from "@/components/ui/form";
import { api } from "@/lib/api/browser";
import type { Environment, Project } from "@/lib/api/types";
import { useAction, useCI } from "@/lib/hooks";

const MODES = [
  { id: "orbit", icon: Zap, title: "Push to deploy", text: "Orbit builds, runs your test command, releases and checks health on every push." },
  { id: "external", icon: Workflow, title: "After CI passes", text: "GitHub Actions runs your tests first, then calls Orbit. The CI job fails if the deployment fails." },
  { id: "manual", icon: GitPullRequest, title: "Manual", text: "Nothing automatic: you press Deploy." },
] as const;

function Step({ n, title, children }: { n: number; title: string; children: React.ReactNode }) {
  return (
    <div className="flex gap-4">
      <span className="grid h-6 w-6 shrink-0 place-items-center rounded-full bg-primary-soft text-xs font-semibold text-primary">{n}</span>
      <div className="min-w-0 flex-1 space-y-2">
        <div className="text-sm font-medium">{title}</div>
        {children}
      </div>
    </div>
  );
}

export function CITab({ project, env }: { project: Project; env: Environment }) {
  const ci = useCI(project.id);
  const [rotate, setRotate] = useState(false);
  const setMode = useAction((ci_mode: string) => api.patch(`environments/${env.id}`, { ci_mode }), { success: "Saved", invalidate: [["project", project.id], ["ci", project.id]] });
  const rotation = useAction(() => api.post(`projects/${project.id}/rotate-secrets`), {
    success: "New secrets generated: update them on GitHub",
    invalidate: [["ci", project.id]],
    onSuccess: () => setRotate(false),
  });
  const github = project.repo_url.includes("github.com");
  const useSsh = useAction(() => api.post(`projects/${project.id}/use-ssh`), {
    success: "Switched to SSH: add the deploy key on GitHub, then deploy again",
    invalidate: [["project", project.id], ["ci", project.id]],
  });

  return (
    <div className="space-y-6">
      <div className="grid gap-3 md:grid-cols-3">
        {MODES.map((m) => {
          const Icon = m.icon;
          return (
            <ChoiceCard key={m.id} selected={env.ci_mode === m.id} onClick={() => setMode.mutate(m.id)}>
              <Icon className="h-5 w-5 text-primary" />
              <div className="mt-3 text-sm font-semibold">{m.title}</div>
              <div className="mt-1 text-xs text-muted-foreground">{m.text}</div>
            </ChoiceCard>
          );
        })}
      </div>

      {ci.isLoading || !ci.data ? (
        <Skeleton className="h-64" />
      ) : (
        <>
          {!project.uses_ssh_git && project.repo_url.startsWith("https://") && (
            <Card>
              <CardHeader title="Private repository?" icon={<KeyRound className="h-4 w-4" />} description="A server cannot clone a private repository over https://. Use a read-only deploy key instead." />
              <CardBody className="space-y-3">
                <p className="text-sm text-muted-foreground">
                  Orbit switches the URL to SSH (<span className="font-mono">git@…</span>) and creates a key that can only read this repository. Then you paste it on GitHub.
                </p>
                <Button size="sm" onClick={() => useSsh.mutate()} loading={useSsh.isPending}>
                  <KeyRound className="h-3.5 w-3.5" /> Use a deploy key
                </Button>
              </CardBody>
            </Card>
          )}

          {project.uses_ssh_git && (
            <Card>
              <CardHeader title="Deploy key" icon={<KeyRound className="h-4 w-4" />} description="Lets your servers clone this private repository, read-only." />
              <CardBody className="space-y-2">
                <p className="text-sm text-muted-foreground">GitHub: repository → Settings → Deploy keys → Add deploy key. Leave “Allow write access” unticked.</p>
                <CopyField value={ci.data.deploy_key} />
              </CardBody>
            </Card>
          )}

          {env.ci_mode === "orbit" && (
            <Card>
              <CardHeader title="Connect the push webhook" icon={<Webhook className="h-4 w-4" />} description={`Then every push to ${env.branch} deploys ${env.name}.`} />
              <CardBody className="space-y-5">
                <Step n={1} title={github ? "GitHub: repository → Settings → Webhooks → Add webhook" : "GitLab: Settings → Webhooks → Add new webhook"}>
                  <div className="grid gap-2 sm:grid-cols-[9rem_1fr] sm:items-center">
                    <span className="text-xs text-muted-foreground">Payload URL</span>
                    <CopyField value={ci.data.webhook_url} />
                    <span className="text-xs text-muted-foreground">Content type</span>
                    <span className="font-mono text-sm">application/json</span>
                    <span className="text-xs text-muted-foreground">{github ? "Secret" : "Secret token"}</span>
                    <CopyField value={ci.data.webhook_secret} secret />
                    <span className="text-xs text-muted-foreground">Events</span>
                    <span className="text-sm">{github ? "Just the push event" : "Push events"}</span>
                  </div>
                </Step>
                <Step n={2} title="Push a commit">
                  <p className="text-sm text-muted-foreground">GitHub sends a ping first (Orbit answers it). The next push to <span className="font-mono">{env.branch}</span> appears in Deployments within seconds.</p>
                </Step>
                {!env.test_command && (
                  <Callout tone="info">Tip: set a test command in Settings and Orbit runs it after the build, before anything goes live.</Callout>
                )}
              </CardBody>
            </Card>
          )}

          {env.ci_mode === "external" && (
            <Card>
              <CardHeader title="GitHub Actions" icon={<Workflow className="h-4 w-4" />} description="Your tests on every push and pull request, then a deployment once they pass." />
              <CardBody className="space-y-5">
                <Step n={1} title="Add the repository secret ORBIT_DEPLOY_HOOK">
                  <p className="text-sm text-muted-foreground">Repository → Settings → Secrets and variables → Actions → New repository secret.</p>
                  <CopyField value={ci.data.deploy_hook_url} secret />
                </Step>
                <Step n={2} title="Commit this file as .github/workflows/orbit.yml">
                  <CodeBlock code={ci.data.workflow} title=".github/workflows/orbit.yml" />
                </Step>
              </CardBody>
            </Card>
          )}

          <div className="flex items-center justify-between rounded-xl border border-border px-5 py-4">
            <div className="text-sm">
              <div className="font-medium">Leaked a secret?</div>
              <div className="text-muted-foreground">Rotate the webhook secret and the deploy hook. The old ones stop working at once.</div>
            </div>
            <Button variant="outline" size="sm" onClick={() => setRotate(true)}><RefreshCw className="h-3.5 w-3.5" /> Rotate</Button>
          </div>
        </>
      )}
      <ConfirmDialog open={rotate} onClose={() => setRotate(false)} onConfirm={() => rotation.mutate()} loading={rotation.isPending} title="Rotate CI secrets?" actionLabel="Rotate">
        GitHub/GitLab webhooks and the GitHub Actions secret must be updated with the new values, or pushes stop deploying.
      </ConfirmDialog>
    </div>
  );
}
