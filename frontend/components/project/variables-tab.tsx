"use client";

import { useState } from "react";
import { Download, Eye, EyeOff, FileUp, KeyRound, Pencil, Plus, Trash2 } from "lucide-react";
import { EnvFillTable } from "@/components/domain/env-fill";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { CopyButton } from "@/components/ui/code";
import { Dialog } from "@/components/ui/dialog";
import { Callout, EmptyState, Skeleton } from "@/components/ui/feedback";
import { Field, Input, Switch, Textarea } from "@/components/ui/form";
import { Badge } from "@/components/ui/status";
import { api } from "@/lib/api/browser";
import type { Environment, FillRow, Variable } from "@/lib/api/types";
import { useAction, useVariables } from "@/lib/hooks";
import { DeployButton } from "./deploy-button";

const SOURCE = { manual: "", generated: "generated", derived: "from domain", imported: "imported" } as const;

function VariableRow({ env, v, onEdit }: { env: Environment; v: Variable; onEdit: () => void }) {
  const [revealed, setRevealed] = useState<string | null>(null);
  const remove = useAction(() => api.put(`environments/${env.id}/variables`, { delete: [v.key] }), { success: `${v.key} removed`, invalidate: [["variables", env.id], ["preflight", env.id]] });
  const value = v.is_secret ? revealed ?? v.preview : v.value ?? "";
  return (
    <div className="group grid items-center gap-2 px-5 py-2.5 sm:grid-cols-[minmax(0,16rem)_1fr_auto]">
      <div className="flex min-w-0 items-center gap-2">
        {v.is_secret && <KeyRound className="h-3.5 w-3.5 shrink-0 text-warning" />}
        <span className="truncate font-mono text-xs font-medium">{v.key}</span>
        {SOURCE[v.source] && <Badge className="hidden md:inline-flex">{SOURCE[v.source]}</Badge>}
      </div>
      <div className="min-w-0 truncate font-mono text-xs text-muted-foreground">{value || <span className="italic">empty</span>}</div>
      <div className="flex items-center gap-0.5 opacity-70 transition-opacity group-hover:opacity-100">
        {v.is_secret && (
          <button
            className="rounded p-1.5 text-muted-foreground hover:bg-muted hover:text-foreground"
            title={revealed ? "Hide" : "Reveal (recorded in the activity journal)"}
            onClick={async () => setRevealed(revealed ? null : (await api.post<{ value: string }>(`environments/${env.id}/variables/reveal`, { key: v.key })).value)}
          >
            {revealed ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
          </button>
        )}
        {(!v.is_secret || revealed) && <CopyButton text={v.is_secret ? revealed ?? "" : v.value ?? ""} />}
        <button className="rounded p-1.5 text-muted-foreground hover:bg-muted hover:text-foreground" title="Edit" onClick={onEdit}><Pencil className="h-3.5 w-3.5" /></button>
        <button className="rounded p-1.5 text-muted-foreground hover:bg-danger-soft hover:text-danger" title="Delete" onClick={() => remove.mutate()}><Trash2 className="h-3.5 w-3.5" /></button>
      </div>
    </div>
  );
}

export function VariablesTab({ env }: { env: Environment }) {
  const variables = useVariables(env.id);
  const [editing, setEditing] = useState<{ key: string; value: string; is_secret: boolean; isNew: boolean } | null>(null);
  const [importing, setImporting] = useState(false);
  const [importText, setImportText] = useState("");
  const [importRows, setImportRows] = useState<FillRow[] | null>(null);
  const [replace, setReplace] = useState(false);
  const [edited, setEdited] = useState<Record<string, string>>({});
  const [dirty, setDirty] = useState(false);

  const save = useAction(
    (v: { key: string; value: string; is_secret: boolean }) => api.put(`environments/${env.id}/variables`, { upsert: [v] }),
    { success: "Saved", invalidate: [["variables", env.id], ["preflight", env.id]], onSuccess: () => { setEditing(null); setDirty(true); } },
  );
  const doImport = useAction(() => api.post<{ rows: FillRow[] }>(`environments/${env.id}/variables/import`, { text: importText, replace }), {
    invalidate: [["variables", env.id], ["preflight", env.id]],
    onSuccess: (r) => { setImportRows(r.rows); setEdited({}); setDirty(true); },
  });
  // The values typed in the import result (keys from the file still to fill, or corrected).
  const saveEdited = useAction(
    () => api.put(`environments/${env.id}/variables`, { upsert: Object.entries(edited).map(([key, value]) => ({ key, value, is_secret: importRows?.find((r) => r.key === key)?.is_secret ?? false })) }),
    { success: "Values saved", invalidate: [["variables", env.id], ["preflight", env.id]], onSuccess: () => { setImporting(false); setEdited({}); } },
  );
  const editRow = (key: string, value: string) => {
    setEdited((e) => ({ ...e, [key]: value }));
    setImportRows((rows) => rows?.map((r) => (r.key === key ? { ...r, value } : r)) ?? rows);
  };

  if (variables.isLoading) return <Skeleton className="h-64" />;
  const list = variables.data ?? [];
  return (
    <div className="space-y-4">
      {dirty && env.current && (
        <Callout tone="info" title="Variables changed" action={<DeployButton env={env} />}>
          They reach the app at the next deployment. Redeploy now to apply them.
        </Callout>
      )}
      <Card>
        <CardHeader
          title="Environment variables"
          description={<>Written to <span className="font-mono">.env</span> on the server at each deployment (readable by root only). Encrypted in Orbit.</>}
          action={
            <>
              <Button variant="outline" size="sm" onClick={() => { setImporting(true); setImportRows(null); setImportText(""); }}><FileUp className="h-3.5 w-3.5" /> Import</Button>
              <a href={`/api/bff/environments/${env.id}/env-file`} className="inline-flex h-8 items-center gap-2 rounded-lg border border-border bg-card px-3 text-sm font-medium hover:bg-muted" title="Download .env (admins; recorded)">
                <Download className="h-3.5 w-3.5" />
              </a>
              <Button size="sm" onClick={() => setEditing({ key: "", value: "", is_secret: false, isNew: true })}><Plus className="h-3.5 w-3.5" /> Add</Button>
            </>
          }
        />
        {list.length === 0 ? (
          <div className="p-5">
            <EmptyState icon={<FileUp className="h-5 w-5" />} title="No variables yet" action={<Button onClick={() => setImporting(true)}>Import your example env file</Button>}>
              Paste <span className="font-mono">.env.production.example</span>: Orbit generates the secrets and fills in your domain.
            </EmptyState>
          </div>
        ) : (
          <div className="divide-y divide-border">
            {list.map((v) => (
              <VariableRow key={v.key} env={env} v={v} onEdit={async () => {
                const value = v.is_secret ? (await api.post<{ value: string }>(`environments/${env.id}/variables/reveal`, { key: v.key })).value : v.value ?? "";
                setEditing({ key: v.key, value, is_secret: v.is_secret, isNew: false });
              }} />
            ))}
          </div>
        )}
      </Card>

      <Dialog
        open={editing !== null}
        onClose={() => setEditing(null)}
        title={editing?.isNew ? "Add a variable" : `Edit ${editing?.key}`}
        footer={<Button onClick={() => editing && save.mutate({ key: editing.key, value: editing.value, is_secret: editing.is_secret })} loading={save.isPending} disabled={!editing?.key}>Save</Button>}
      >
        {editing && (
          <div className="space-y-4">
            <Field label="Name">
              <Input value={editing.key} disabled={!editing.isNew} onChange={(e) => setEditing({ ...editing, key: e.target.value.toUpperCase().replace(/[^A-Z0-9_]/g, "_") })} className="font-mono" placeholder="STRIPE_SECRET_KEY" autoFocus />
            </Field>
            <Field label="Value">
              <Textarea value={editing.value} onChange={(e) => setEditing({ ...editing, value: e.target.value })} className="min-h-20 font-mono text-xs" spellCheck={false} />
            </Field>
            <Switch checked={editing.is_secret} onChange={(is_secret) => setEditing({ ...editing, is_secret })} label="Secret" description="Masked everywhere; revealing it is recorded in the activity journal." />
          </div>
        )}
      </Dialog>

      <Dialog
        open={importing}
        onClose={() => setImporting(false)}
        size="xl"
        title="Import an env file"
        description={replace ? "The file’s values replace the current ones (secrets Orbit generated are kept). Placeholders like REPLACE_generate become strong random secrets." : "Real values in your file (your API keys…) replace Orbit’s. Placeholders and empty values never erase what Orbit already has. REPLACE_generate becomes a strong random secret."}
        footer={importRows ? (Object.keys(edited).length ? <Button onClick={() => saveEdited.mutate()} loading={saveEdited.isPending}>Save {Object.keys(edited).length} value(s)</Button> : <Button onClick={() => setImporting(false)}>Done</Button>) : <Button onClick={() => doImport.mutate()} loading={doImport.isPending} disabled={!importText.trim()}>Import & fill</Button>}
      >
        {importRows ? (
          <EnvFillTable rows={importRows} onChange={editRow} />
        ) : (
          <div className="space-y-3">
            <Textarea value={importText} onChange={(e) => setImportText(e.target.value)} className="min-h-64 font-mono text-xs" placeholder="KEY=value" spellCheck={false} />
            <Switch checked={replace} onChange={setReplace} label="Replace current values" description="Use it when the wrong file was imported (for example .env.example instead of .env.production.example)." />
          </div>
        )}
        {importRows && importRows.some((r) => r.status === "needs_input") && (
          <Callout tone="warning" className="mt-3">Fill the highlighted values in the list, then press Save. You can also edit any variable later from the list (pencil icon).</Callout>
        )}
      </Dialog>
    </div>
  );
}
