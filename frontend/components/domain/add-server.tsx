"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { CodeBlock } from "@/components/ui/code";
import { Dialog } from "@/components/ui/dialog";
import { ChoiceCard, Field, Input } from "@/components/ui/form";
import { api } from "@/lib/api/browser";
import type { Server } from "@/lib/api/types";
import { useAction, useProviders, useRegions, useSizes, useSSHKey } from "@/lib/hooks";
import { ProviderConnect, ProviderLogo } from "./provider-connect";
import { RegionPicker, SizePicker } from "./size-picker";

export function AddServerDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const router = useRouter();
  const providers = useProviders();
  const sshKey = useSSHKey();
  const [mode, setMode] = useState<number | "custom" | "connect" | null>(null);
  const [form, setForm] = useState({ name: "web-1", region: "", size: "", ipv4: "", ssh_user: "root", ssh_port: 22 });
  const account = typeof mode === "number" ? mode : null;
  const regions = useRegions(account);
  const sizes = useSizes(account, form.region);

  useEffect(() => {
    if (regions.data?.length && !form.region) setForm((f) => ({ ...f, region: regions.data![0].id }));
  }, [regions.data, form.region]);
  useEffect(() => {
    if (sizes.data?.length && !sizes.data.some((s) => s.id === form.size)) setForm((f) => ({ ...f, size: (sizes.data!.find((s) => s.tier === "recommended") ?? sizes.data![0]).id }));
  }, [sizes.data, form.size]);

  const create = useAction(
    () => api.post<Server>("servers", account ? { name: form.name, account, region: form.region, size: form.size } : { name: form.name, ipv4: form.ipv4, ssh_user: form.ssh_user, ssh_port: form.ssh_port }),
    { success: "Server on its way", invalidate: [["servers"]], onSuccess: (s) => { onClose(); router.push(`/servers/${s.id}`); } },
  );

  return (
    <Dialog
      open={open}
      onClose={onClose}
      size="xl"
      title="Add a server"
      description="Orbit creates it (or connects to yours), installs Docker, a firewall and automatic security updates."
      footer={mode !== null && mode !== "connect" && <Button onClick={() => create.mutate()} loading={create.isPending} disabled={!form.name || (account ? !form.size : !form.ipv4)}>{account ? "Create server" : "Connect server"}</Button>}
    >
      <div className="space-y-6">
        <div className="grid gap-3 sm:grid-cols-3">
          {(providers.data ?? []).map((a) => (
            <ChoiceCard key={a.id} selected={mode === a.id} onClick={() => { setMode(a.id); setForm((f) => ({ ...f, region: "", size: "" })); }}>
              <div className="flex items-center gap-3"><ProviderLogo kind={a.kind} size={28} /><div className="min-w-0"><div className="truncate text-sm font-medium">{a.name}</div><div className="truncate text-xs text-muted-foreground">{a.kind_label}</div></div></div>
            </ChoiceCard>
          ))}
          <ChoiceCard selected={mode === "custom"} onClick={() => setMode("custom")}>
            <div className="flex items-center gap-3"><ProviderLogo kind="custom" size={28} /><div><div className="text-sm font-medium">My own server</div><div className="text-xs text-muted-foreground">Over SSH</div></div></div>
          </ChoiceCard>
          <ChoiceCard selected={mode === "connect"} onClick={() => setMode("connect")}>
            <div className="text-sm font-medium">+ Connect a cloud</div>
            <div className="text-xs text-muted-foreground">Hetzner, DigitalOcean, AWS, OVHcloud, Demo</div>
          </ChoiceCard>
        </div>

        {mode === "connect" && <ConnectPicker onConnected={(id) => { providers.refetch(); setMode(id); }} />}

        {account && (
          <>
            <Field group label="Region"><RegionPicker regions={regions.data ?? []} value={form.region} onChange={(region) => setForm({ ...form, region, size: "" })} loading={regions.isLoading} /></Field>
            <Field group label="Size"><SizePicker sizes={sizes.data ?? []} value={form.size} onChange={(size) => setForm({ ...form, size })} loading={sizes.isLoading || !form.region} /></Field>
          </>
        )}
        {mode === "custom" && (
          <>
            <div>
              <div className="mb-2 text-sm font-medium">Run this once on the server, as root</div>
              {sshKey.data && <CodeBlock code={sshKey.data.install_command} />}
            </div>
            <div className="grid gap-4 sm:grid-cols-[1fr_8rem_6rem]">
              <Field label="Public IPv4"><Input value={form.ipv4} onChange={(e) => setForm({ ...form, ipv4: e.target.value.trim() })} className="font-mono" placeholder="203.0.113.10" /></Field>
              <Field label="SSH user"><Input value={form.ssh_user} onChange={(e) => setForm({ ...form, ssh_user: e.target.value })} className="font-mono" /></Field>
              <Field label="Port"><Input type="number" value={form.ssh_port} onChange={(e) => setForm({ ...form, ssh_port: Number(e.target.value) })} /></Field>
            </div>
          </>
        )}
        {mode !== null && mode !== "connect" && (
          <Field label="Name" hint="Lowercase letters, digits and dashes.">
            <Input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value.toLowerCase().replace(/[^a-z0-9-]/g, "-") })} className="max-w-xs font-mono" />
          </Field>
        )}
      </div>
    </Dialog>
  );
}

function ConnectPicker({ onConnected }: { onConnected: (id: number) => void }) {
  const [kind, setKind] = useState<"hetzner" | "digitalocean" | "aws" | "ovh" | "demo">("hetzner");
  return (
    <div className="space-y-4 rounded-xl border border-border bg-subtle p-4">
      <div className="flex flex-wrap gap-2">
        {(["hetzner", "digitalocean", "aws", "ovh", "demo"] as const).map((k) => (
          <button key={k} onClick={() => setKind(k)} className={`flex items-center gap-2 rounded-lg border px-3 py-1.5 text-sm ${kind === k ? "border-primary bg-primary-soft" : "border-border bg-card"}`}>
            <ProviderLogo kind={k} size={20} /> {k === "digitalocean" ? "DigitalOcean" : k === "aws" ? "AWS" : k === "ovh" ? "OVHcloud" : k[0].toUpperCase() + k.slice(1)}
          </button>
        ))}
      </div>
      <ProviderConnect key={kind} kind={kind} onConnected={(a) => onConnected(a.id)} />
    </div>
  );
}
