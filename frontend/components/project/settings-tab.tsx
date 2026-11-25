"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/dialog";
import { Field, Input, Select, Switch } from "@/components/ui/form";
import { api } from "@/lib/api/browser";
import type { Environment, Project } from "@/lib/api/types";
import { useAction, useServers } from "@/lib/hooks";

export function SettingsTab({ project, env }: { project: Project; env: Environment }) {
  const router = useRouter();
  const servers = useServers();
  const [e, setE] = useState(env);
  const [composeFiles, setComposeFiles] = useState(project.compose_files.join(", "));
  const [danger, setDanger] = useState<"stop" | "env" | "project" | null>(null);
  useEffect(() => setE(env), [env]);

  const saveEnv = useAction(
    () => api.patch(`environments/${env.id}`, {
      name: e.name, branch: e.branch, domain: e.domain, server: e.server, health_path: e.health_path, test_command: e.test_command,
      pre_deploy_backup: e.pre_deploy_backup, rollback_on_failure: e.rollback_on_failure, kind: e.kind,
    }),
    { success: "Environment saved", invalidate: [["project", project.id], ["preflight", env.id]] },
  );
  const saveProject = useAction(() => api.patch(`projects/${project.id}`, { compose_files: composeFiles.split(",").map((s) => s.trim()).filter(Boolean) }), {
    success: "Project saved",
    invalidate: [["project", project.id]],
  });
  const stop = useAction(() => api.post(`environments/${env.id}/stop`, { confirm: env.slug }), { success: "Stopped (data kept)", invalidate: [["project", project.id]], onSuccess: () => setDanger(null) });
  const deleteEnv = useAction(() => api.del(`environments/${env.id}`), { success: "Environment deleted", invalidate: [["project", project.id]], onSuccess: () => setDanger(null) });
  const deleteProject = useAction(() => api.del(`projects/${project.id}`, { confirm: project.slug }), { success: "Project deleted", onSuccess: () => router.push("/projects") });

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader title={`Environment · ${env.name}`} description="Changes apply at the next deployment." action={<Button size="sm" onClick={() => saveEnv.mutate()} loading={saveEnv.isPending}>Save</Button>} />
        <CardBody className="grid gap-4 md:grid-cols-2">
          <Field label="Name"><Input value={e.name} onChange={(x) => setE({ ...e, name: x.target.value })} /></Field>
          <Field label="Kind">
            <Select value={e.kind} onChange={(x) => setE({ ...e, kind: x.target.value as Environment["kind"] })}>
              <option value="production">Production (strict checks)</option>
              <option value="staging">Staging</option>
              <option value="preview">Preview</option>
            </Select>
          </Field>
          <Field label="Branch"><Input value={e.branch} onChange={(x) => setE({ ...e, branch: x.target.value })} className="font-mono" /></Field>
          <Field label="Domain" optional><Input value={e.domain} onChange={(x) => setE({ ...e, domain: x.target.value })} className="font-mono" placeholder="www.example.com" /></Field>
          <Field label="Server" hint="Moving to another server: deploy again there, then restore a backup.">
            <Select value={e.server ?? ""} onChange={(x) => setE({ ...e, server: x.target.value ? Number(x.target.value) : null })}>
              <option value="">No server</option>
              {(servers.data ?? []).map((s) => <option key={s.id} value={s.id}>{s.name} ({s.ipv4 ?? s.status})</option>)}
            </Select>
          </Field>
          <Field label="Health check" hint="A path through the proxy (/api/v1/health/) or a full URL on the server (http://127.0.0.1:3000/).">
            <Input value={e.health_path} onChange={(x) => setE({ ...e, health_path: x.target.value })} className="font-mono" />
          </Field>
          <Field label="Test command" hint="Runs on the server after the build, before release. Empty = no tests." className="md:col-span-2" optional>
            <Input value={e.test_command} onChange={(x) => setE({ ...e, test_command: x.target.value })} className="font-mono text-xs" placeholder="docker compose run --rm backend python manage.py test" />
          </Field>
          <Switch checked={e.pre_deploy_backup} onChange={(v) => setE({ ...e, pre_deploy_backup: v })} label="Back up before every update" description="The update waits for a verified backup (as deploy.sh does)." />
          <Switch checked={e.rollback_on_failure} onChange={(v) => setE({ ...e, rollback_on_failure: v })} label="Roll back automatically" description="If the new version fails to start or answer, the previous one comes back." />
        </CardBody>
      </Card>

      <Card>
        <CardHeader title="Project" action={<Button size="sm" variant="outline" onClick={() => saveProject.mutate()} loading={saveProject.isPending}>Save</Button>} />
        <CardBody>
          <Field label="Compose files" hint="In order, comma-separated. Orbit adds its own overlay (.orbit/docker-compose.orbit.yml) after them for scaling.">
            <Input value={composeFiles} onChange={(x) => setComposeFiles(x.target.value)} className="font-mono text-xs" />
          </Field>
        </CardBody>
      </Card>

      <Card className="border-danger/30">
        <CardHeader title="Danger zone" />
        <CardBody className="space-y-3">
          {[
            { id: "stop" as const, title: "Stop this environment", text: "docker compose down. Data volumes are kept; deploy again to restart.", label: "Stop" },
            { id: "env" as const, title: "Delete this environment from Orbit", text: "Containers on the server keep running; Orbit forgets them.", label: "Delete environment" },
            { id: "project" as const, title: "Delete the whole project", text: "Every environment, variable and deployment history in Orbit.", label: "Delete project" },
          ].map((d) => (
            <div key={d.id} className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border px-4 py-3">
              <div className="text-sm"><div className="font-medium">{d.title}</div><div className="text-muted-foreground">{d.text}</div></div>
              <Button variant="danger-soft" size="sm" onClick={() => setDanger(d.id)}>{d.label}</Button>
            </div>
          ))}
        </CardBody>
      </Card>

      <ConfirmDialog open={danger === "stop"} onClose={() => setDanger(null)} onConfirm={() => stop.mutate()} loading={stop.isPending} title={`Stop ${env.name}?`} confirmText={env.slug} actionLabel="Stop">The site goes offline until the next deployment.</ConfirmDialog>
      <ConfirmDialog open={danger === "env"} onClose={() => setDanger(null)} onConfirm={() => deleteEnv.mutate()} loading={deleteEnv.isPending} title={`Delete ${env.name}?`} confirmText={env.slug} actionLabel="Delete">Its variables and history are deleted from Orbit.</ConfirmDialog>
      <ConfirmDialog open={danger === "project"} onClose={() => setDanger(null)} onConfirm={() => deleteProject.mutate()} loading={deleteProject.isPending} title={`Delete ${project.name}?`} confirmText={project.slug} actionLabel="Delete project">This cannot be undone.</ConfirmDialog>
    </div>
  );
}
