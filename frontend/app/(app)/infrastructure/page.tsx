"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { CloudCog, Database, Globe, KeyRound, Map as MapIcon, Plus, Server as ServerIcon, Trash2, Wallet } from "lucide-react";
import { ProviderConnect, ProviderLogo } from "@/components/domain/provider-connect";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader, PageHeader, Stat } from "@/components/ui/card";
import { CodeBlock, CopyField } from "@/components/ui/code";
import { ConfirmDialog, Dialog } from "@/components/ui/dialog";
import { Callout, EmptyState, PageLoader } from "@/components/ui/feedback";
import { ChoiceCard, Field, Input } from "@/components/ui/form";
import { Badge, StatusDot } from "@/components/ui/status";
import { Tabs } from "@/components/ui/tabs";
import { api } from "@/lib/api/browser";
import type { CloudAccount, ProviderKind, StorageTarget } from "@/lib/api/types";
import { PROVIDERS, STORAGE_GUIDES } from "@/lib/guides";
import { useAction, useEnvironments, useMe, useProviders, useServers, useSSHKey, useStorage } from "@/lib/hooks";
import { money, timeAgo } from "@/lib/format";

function MapTab() {
  const servers = useServers();
  const environments = useEnvironments();
  const list = servers.data ?? [];
  const byProvider = list.reduce<Record<string, number>>((acc, s) => ({ ...acc, [s.provider_label]: (acc[s.provider_label] ?? 0) + Number(s.price_monthly) }), {});
  const total = Object.values(byProvider).reduce((a, b) => a + b, 0);
  return (
    <div className="space-y-6">
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Stat label="Servers" value={list.length} icon={<ServerIcon className="h-4 w-4" />} />
        <Stat label="vCPU" value={list.reduce((a, s) => a + s.vcpus, 0)} />
        <Stat label="Memory" value={`${list.reduce((a, s) => a + s.memory_gb, 0)} GB`} />
        <Stat label="Monthly" value={money(total, "")} icon={<Wallet className="h-4 w-4" />} hint={Object.entries(byProvider).map(([k, v]) => `${k} ${money(v, "")}`).join(" · ") || "—"} />
      </div>
      {list.length === 0 ? (
        <EmptyState icon={<MapIcon className="h-5 w-5" />} title="Nothing to map yet">Your servers and what runs on them appear here.</EmptyState>
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          {list.map((s) => {
            const envs = (environments.data ?? []).filter((e) => e.server === s.id);
            return (
              <Card key={s.id} className="p-5">
                <Link href={`/servers/${s.id}`} className="flex items-center gap-3">
                  <ProviderLogo kind={s.provider} size={32} />
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2 font-medium"><StatusDot status={s.status} /> {s.name}</div>
                    <div className="font-mono text-xs text-muted-foreground">{s.ipv4} · {s.region || "own"} · {s.size || "custom"}</div>
                  </div>
                  <span className="text-sm tabular-nums text-muted-foreground">{money(s.price_monthly)}</span>
                </Link>
                <div className="mt-4 space-y-3">
                  {envs.length === 0 && <div className="rounded-lg border border-dashed border-border px-3 py-4 text-center text-xs text-muted-foreground">idle</div>}
                  {envs.map((e) => (
                    <Link key={e.id} href={`/projects/${e.project}?env=${e.id}`} className="block rounded-xl border border-border bg-subtle p-3 hover:border-input">
                      <div className="flex items-center gap-2 text-sm">
                        <StatusDot status={e.status} />
                        <span className="font-medium">{e.project_name}</span>
                        <span className="text-muted-foreground">{e.name}</span>
                        {e.domain && <span className="ml-auto flex items-center gap-1 truncate text-xs text-muted-foreground"><Globe className="h-3 w-3" /> {e.domain}</span>}
                      </div>
                      <div className="mt-2 flex flex-wrap gap-1.5">
                        {e.services.map((svc) => (
                          <Badge key={svc.name} tone={svc.stateful ? "warning" : svc.scalable ? "primary" : "neutral"}>
                            {svc.stateful && <Database className="h-3 w-3" />} {svc.name}{svc.replicas > 1 ? ` ×${svc.replicas}` : ""}
                          </Badge>
                        ))}
                      </div>
                    </Link>
                  ))}
                </div>
              </Card>
            );
          })}
        </div>
      )}
    </div>
  );
}

function ProvidersTab({ admin, autoAdd }: { admin: boolean; autoAdd: boolean }) {
  const providers = useProviders();
  const [adding, setAdding] = useState<ProviderKind | "pick" | null>(autoAdd ? "pick" : null);
  const [removing, setRemoving] = useState<CloudAccount | null>(null);
  const remove = useAction((a: CloudAccount) => api.del(`providers/${a.id}`), { success: "Disconnected", invalidate: [["providers"]], onSuccess: () => setRemoving(null) });
  const verify = useAction((a: CloudAccount) => api.post(`providers/${a.id}/verify`), { success: "Credentials still work", invalidate: [["providers"]] });
  return (
    <div className="space-y-4">
      <Card>
        <CardHeader title="Cloud accounts" description="API credentials are encrypted at rest and never sent back to the browser." action={admin && <Button size="sm" onClick={() => setAdding("pick")}><Plus className="h-3.5 w-3.5" /> Connect</Button>} />
        {(providers.data ?? []).length === 0 ? (
          <div className="px-5 py-10 text-center text-sm text-muted-foreground">No cloud connected yet.</div>
        ) : (
          <div className="divide-y divide-border">
            {providers.data!.map((a) => (
              <div key={a.id} className="flex items-center gap-4 px-5 py-3">
                <ProviderLogo kind={a.kind} size={32} />
                <div className="min-w-0 flex-1">
                  <div className="text-sm font-medium">{a.name}</div>
                  <div className="truncate text-xs text-muted-foreground">{a.account_label} · verified {timeAgo(a.verified_at)}</div>
                </div>
                <Badge>{a.server_count} server{a.server_count === 1 ? "" : "s"}</Badge>
                {admin && (
                  <>
                    <Button size="xs" variant="ghost" onClick={() => verify.mutate(a)}>Test</Button>
                    <button className="rounded p-1.5 text-muted-foreground hover:bg-danger-soft hover:text-danger" onClick={() => setRemoving(a)} aria-label="Disconnect"><Trash2 className="h-3.5 w-3.5" /></button>
                  </>
                )}
              </div>
            ))}
          </div>
        )}
      </Card>
      <Dialog open={adding !== null} onClose={() => setAdding(null)} size="xl" title="Connect a cloud">
        {adding === "pick" ? (
          <div className="grid gap-3 sm:grid-cols-2">
            {PROVIDERS.map((p) => (
              <ChoiceCard key={p.kind} selected={false} onClick={() => setAdding(p.kind)}>
                <div className="flex items-center gap-3"><ProviderLogo kind={p.kind} size={32} /><div><div className="text-sm font-medium">{p.name}</div><div className="text-xs text-muted-foreground">{p.tagline}</div></div></div>
              </ChoiceCard>
            ))}
          </div>
        ) : adding ? (
          <ProviderConnect kind={adding} onConnected={() => { setAdding(null); providers.refetch(); }} />
        ) : null}
      </Dialog>
      <ConfirmDialog open={removing !== null} onClose={() => setRemoving(null)} onConfirm={() => removing && remove.mutate(removing)} loading={remove.isPending} title={`Disconnect ${removing?.name}?`} actionLabel="Disconnect">
        Orbit forgets the token. Servers must be deleted or moved first.
      </ConfirmDialog>
    </div>
  );
}

function StorageTab({ admin, autoAdd }: { admin: boolean; autoAdd: boolean }) {
  const storage = useStorage();
  const [open, setOpen] = useState(autoAdd);
  const [form, setForm] = useState({ name: "Backups", provider: "ovh", endpoint_url: "https://s3.bhs.io.cloud.ovh.net", region: "", bucket: "", prefix: "orbit", access_key: "", secret_key: "" });
  const create = useAction(() => api.post<StorageTarget>("storage", form), { success: "Storage verified and added", invalidate: [["storage"], ["policy"]], onSuccess: () => setOpen(false) });
  const remove = useAction((t: StorageTarget) => api.del(`storage/${t.id}`), { success: "Removed", invalidate: [["storage"]] });
  const guide = STORAGE_GUIDES[form.provider];
  return (
    <div className="space-y-4">
      <Card>
        <CardHeader title="Off-site backup storage" description="Any S3-compatible bucket. Orbit writes a test object to check the keys before saving them." action={admin && <Button size="sm" onClick={() => setOpen(true)}><Plus className="h-3.5 w-3.5" /> Add storage</Button>} />
        {(storage.data?.targets ?? []).length === 0 ? (
          <div className="px-5 py-10 text-center text-sm text-muted-foreground">No storage yet: backups stay on the servers.</div>
        ) : (
          <div className="divide-y divide-border">
            {storage.data!.targets.map((t) => (
              <div key={t.id} className="flex items-center gap-4 px-5 py-3">
                <Database className="h-5 w-5 text-muted-foreground" />
                <div className="min-w-0 flex-1">
                  <div className="text-sm font-medium">{t.name} <span className="text-muted-foreground">· {t.provider_label}</span></div>
                  <div className="truncate font-mono text-xs text-muted-foreground">s3://{t.bucket}/{t.prefix}</div>
                </div>
                <Badge>{t.in_use} env.</Badge>
                {admin && <button className="rounded p-1.5 text-muted-foreground hover:bg-danger-soft hover:text-danger" onClick={() => remove.mutate(t)} aria-label="Remove"><Trash2 className="h-3.5 w-3.5" /></button>}
              </div>
            ))}
          </div>
        )}
      </Card>
      <Dialog open={open} onClose={() => setOpen(false)} size="lg" title="Add backup storage" footer={<Button onClick={() => create.mutate()} loading={create.isPending} disabled={!form.bucket || !form.access_key || !form.secret_key}>Verify & add</Button>}>
        <div className="space-y-4">
          <div className="flex flex-wrap gap-2">
            {Object.entries(storage.data?.providers ?? {}).map(([k, v]) => (
              <button key={k} onClick={() => setForm({ ...form, provider: k, endpoint_url: STORAGE_GUIDES[k]?.endpoint?.includes("<") ? "" : STORAGE_GUIDES[k]?.endpoint ?? "" })} className={`rounded-lg border px-3 py-1.5 text-sm ${form.provider === k ? "border-primary bg-primary-soft" : "border-border"}`}>{v.label}</button>
            ))}
          </div>
          {guide && (
            <ol className="list-decimal space-y-1 rounded-xl bg-subtle p-4 pl-8 text-sm text-muted-foreground">
              {guide.steps.map((s, i) => <li key={i}>{s}</li>)}
            </ol>
          )}
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Name"><Input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
            <Field label="Bucket"><Input value={form.bucket} onChange={(e) => setForm({ ...form, bucket: e.target.value })} className="font-mono" /></Field>
            {form.provider !== "aws" && <Field label="Endpoint URL" hint={guide?.endpoint}><Input value={form.endpoint_url} onChange={(e) => setForm({ ...form, endpoint_url: e.target.value })} className="font-mono text-xs" /></Field>}
            <Field label="Region" hint={guide?.regionHint} optional><Input value={form.region} onChange={(e) => setForm({ ...form, region: e.target.value })} className="font-mono" /></Field>
            <Field label="Access key"><Input value={form.access_key} onChange={(e) => setForm({ ...form, access_key: e.target.value })} className="font-mono" autoComplete="off" /></Field>
            <Field label="Secret key"><Input type="password" value={form.secret_key} onChange={(e) => setForm({ ...form, secret_key: e.target.value })} className="font-mono" autoComplete="off" /></Field>
            <Field label="Folder prefix" optional><Input value={form.prefix} onChange={(e) => setForm({ ...form, prefix: e.target.value })} className="font-mono" /></Field>
          </div>
          <Callout tone="info">Once added, every environment without storage starts copying its backups here.</Callout>
        </div>
      </Dialog>
    </div>
  );
}

function KeyTab() {
  const key = useSSHKey();
  if (!key.data) return <PageLoader />;
  return (
    <Card>
      <CardHeader title="Orbit's SSH key" icon={<KeyRound className="h-4 w-4" />} description="Generated for this installation. Orbit registers it with your clouds automatically; for your own servers, add it yourself." />
      <CardBody className="space-y-4">
        <div><div className="mb-1 text-xs text-muted-foreground">Public key</div><CopyField value={key.data.public_key} /></div>
        <div><div className="mb-1 text-xs text-muted-foreground">Fingerprint</div><CopyField value={key.data.fingerprint} /></div>
        <div>
          <div className="mb-1 text-xs text-muted-foreground">Add it to a server (run as root)</div>
          <CodeBlock code={key.data.install_command} />
        </div>
        <Callout tone="info">The private key never leaves Orbit’s database, where it is encrypted with FERNET_KEY.</Callout>
      </CardBody>
    </Card>
  );
}

function InfrastructureView() {
  const params = useSearchParams();
  const me = useMe();
  const [tab, setTab] = useState(params.get("tab") ?? "map");
  useEffect(() => {
    if (params.get("tab")) setTab(params.get("tab")!);
  }, [params]);
  const admin = me.data?.role === "admin" || me.data?.role === "owner";
  const autoAdd = Boolean(params.get("add"));
  return (
    <>
      <PageHeader title="Infrastructure" description="Your clouds, your machines, where your backups go, and what it all costs." />
      <Tabs
        className="mb-6"
        value={tab}
        onChange={setTab}
        items={[
          { id: "map", label: "Map & cost", icon: <MapIcon className="h-4 w-4" /> },
          { id: "providers", label: "Cloud accounts", icon: <CloudCog className="h-4 w-4" /> },
          { id: "storage", label: "Backup storage", icon: <Database className="h-4 w-4" /> },
          { id: "ssh", label: "SSH key", icon: <KeyRound className="h-4 w-4" /> },
        ]}
      />
      <div className="animate-rise" key={tab}>
        {tab === "map" && <MapTab />}
        {tab === "providers" && <ProvidersTab admin={admin} autoAdd={autoAdd && params.get("tab") === "providers"} />}
        {tab === "storage" && <StorageTab admin={admin} autoAdd={autoAdd && params.get("tab") === "storage"} />}
        {tab === "ssh" && <KeyTab />}
      </div>
    </>
  );
}

export default function InfrastructurePage() {
  return (
    <Suspense fallback={<PageLoader />}>
      <InfrastructureView />
    </Suspense>
  );
}
