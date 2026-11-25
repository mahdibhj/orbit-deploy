"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Field, Input, Select } from "@/components/ui/form";
import { api } from "@/lib/api/browser";
import type { Environment, Project } from "@/lib/api/types";
import { useAction, useServers } from "@/lib/hooks";

export function NewEnvironmentDialog({ project, open, onClose, onCreated }: { project: Project; open: boolean; onClose: () => void; onCreated: (id: number) => void }) {
  const servers = useServers();
  const [form, setForm] = useState({ name: "Staging", kind: "staging", branch: "develop", domain: "", server: "" });
  const create = useAction(
    () => api.post<Environment>("environments", { ...form, project: project.id, server: form.server ? Number(form.server) : null }),
    { success: "Environment created: add its variables next", invalidate: [["project", project.id]], onSuccess: (e) => { onClose(); onCreated(e.id); } },
  );
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="Add an environment"
      description="Another running copy of this project, typically a staging site on its own branch."
      footer={<Button onClick={() => create.mutate()} loading={create.isPending} disabled={!form.name}>Create</Button>}
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Name"><Input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
        <Field label="Kind">
          <Select value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value })}>
            <option value="production">Production</option>
            <option value="staging">Staging</option>
            <option value="preview">Preview</option>
          </Select>
        </Field>
        <Field label="Branch"><Input value={form.branch} onChange={(e) => setForm({ ...form, branch: e.target.value })} className="font-mono" /></Field>
        <Field label="Domain" optional><Input value={form.domain} onChange={(e) => setForm({ ...form, domain: e.target.value })} placeholder="staging.example.com" className="font-mono" /></Field>
        <Field label="Server" className="sm:col-span-2" hint="A compose file with fixed container names allows one environment of a project per server.">
          <Select value={form.server} onChange={(e) => setForm({ ...form, server: e.target.value })}>
            <option value="">Choose later</option>
            {(servers.data ?? []).map((s) => <option key={s.id} value={s.id}>{s.name} · {s.environments.length} env.</option>)}
          </Select>
        </Field>
      </div>
    </Dialog>
  );
}
