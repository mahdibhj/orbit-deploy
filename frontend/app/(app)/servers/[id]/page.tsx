"use client";

import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Suspense, useEffect, useRef, useState } from "react";
import { ChevronLeft, Cpu, Maximize2, Plus, Power, RefreshCw, Shield, Terminal, Trash2, X } from "lucide-react";
import { ProviderLogo } from "@/components/domain/provider-connect";
import { SizePicker } from "@/components/domain/size-picker";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader, Row } from "@/components/ui/card";
import { AreaChart, Meter } from "@/components/ui/chart";
import { CopyField } from "@/components/ui/code";
import { ConfirmDialog, Dialog } from "@/components/ui/dialog";
import { Callout, PageLoader } from "@/components/ui/feedback";
import { Input, Select } from "@/components/ui/form";
import { Badge, StatusBadge, isActive } from "@/components/ui/status";
import { Segmented } from "@/components/ui/tabs";
import { api } from "@/lib/api/browser";
import type { Container, FirewallRule, MetricPoint } from "@/lib/api/types";
import { useAction, useMe, useServer, useSizes } from "@/lib/hooks";
import { useLive } from "@/lib/live";
import { bytes, dateTime, money, timeAgo } from "@/lib/format";

function ProvisionLog({ id, active }: { id: number; active: boolean }) {
  const log = useQuery({ queryKey: ["server-log", id], queryFn: () => api.get<{ log: string }>(`servers/${id}/log`), refetchInterval: active ? 2000 : false });
  const box = useRef<HTMLPreElement>(null);
  useEffect(() => {
    if (box.current) box.current.scrollTop = box.current.scrollHeight;
  }, [log.data]);
  return (
    <pre ref={box} className="terminal max-h-80 overflow-auto rounded-xl border border-white/10 p-4 font-mono text-[12px] leading-relaxed whitespace-pre-wrap">
      {log.data?.log || "Starting…"}
    </pre>
  );
}

function Firewall({ id, rules, sshPort, editable }: { id: number; rules: FirewallRule[]; sshPort: number; editable: boolean }) {
  const [draft, setDraft] = useState(rules);
  useEffect(() => setDraft(rules), [rules]);
  const save = useAction(() => api.put(`servers/${id}/firewall`, draft), { success: "Firewall rules applied", invalidate: [["server", id]] });
  const changed = JSON.stringify(draft) !== JSON.stringify(rules);
  return (
    <Card>
      <CardHeader
        title="Firewall"
        icon={<Shield className="h-4 w-4" />}
        description="Everything not listed is blocked. Docker containers only publish what the proxy needs (80/443)."
        action={editable && changed && <Button size="sm" onClick={() => save.mutate()} loading={save.isPending}>Apply</Button>}
      />
      <div className="divide-y divide-border">
        {draft.map((r, i) => (
          <div key={i} className="grid grid-cols-[5rem_5rem_1fr_auto] items-center gap-2 px-5 py-2">
            <Input value={r.port} disabled={!editable} onChange={(e) => setDraft(draft.map((x, j) => (j === i ? { ...x, port: e.target.value } : x)))} className="h-8 font-mono text-xs" />
            <Select value={r.protocol} disabled={!editable} onChange={(e) => setDraft(draft.map((x, j) => (j === i ? { ...x, protocol: e.target.value as "tcp" | "udp" } : x)))} className="h-8 text-xs">
              <option value="tcp">TCP</option>
              <option value="udp">UDP</option>
            </Select>
            <Input value={r.source} disabled={!editable} onChange={(e) => setDraft(draft.map((x, j) => (j === i ? { ...x, source: e.target.value } : x)))} className="h-8 font-mono text-xs" placeholder="any or 1.2.3.4/32" title={r.label} />
            {editable && String(r.port) !== String(sshPort) ? (
              <button onClick={() => setDraft(draft.filter((_, j) => j !== i))} className="rounded p-1 text-muted-foreground hover:bg-danger-soft hover:text-danger" aria-label="Remove rule"><X className="h-3.5 w-3.5" /></button>
            ) : <span className="w-6" />}
          </div>
        ))}
      </div>
      {editable && (
        <div className="border-t border-border px-5 py-2">
          <button onClick={() => setDraft([...draft, { port: "", protocol: "tcp", source: "any" }])} className="flex items-center gap-1.5 text-sm text-primary hover:underline"><Plus className="h-3.5 w-3.5" /> Add rule</button>
        </div>
      )}
    </Card>
  );
}

function ServerView() {
  const { id } = useParams<{ id: string }>();
  const sid = Number(id);
  const router = useRouter();
  const params = useSearchParams();
  const client = useQueryClient();
  const me = useMe();
  const server = useServer(sid);
  const [range, setRange] = useState<"1h" | "6h" | "24h" | "7d">("1h");
  const [resizing, setResizing] = useState(false);
  const [newSize, setNewSize] = useState("");
  const [confirm, setConfirm] = useState<"reboot" | "delete" | null>(null);
  const metrics = useQuery({
    queryKey: ["metrics", sid, range],
    queryFn: () => api.get<{ points: MetricPoint[]; containers: Container[] }>(`servers/${sid}/metrics`, { range }),
    enabled: server.data?.status === "ready" || server.data?.status === "unreachable",
    refetchInterval: 60_000,
  });
  const sizes = useSizes(resizing ? server.data?.account : null, server.data?.region);
  useLive(`/ws/servers/${sid}/`, () => {
    client.invalidateQueries({ queryKey: ["server", sid] });
    client.invalidateQueries({ queryKey: ["server-log", sid] });
  });
  useEffect(() => {
    if (params.get("resize") && server.data?.managed) setResizing(true);
  }, [params, server.data?.managed]);

  const resize = useAction(() => api.post(`servers/${sid}/resize`, { size: newSize }), { success: "Resizing: the server is offline for a few minutes", invalidate: [["server", sid]], onSuccess: () => setResizing(false) });
  const reboot = useAction(() => api.post(`servers/${sid}/reboot`), { success: "Rebooting", invalidate: [["server", sid]], onSuccess: () => setConfirm(null) });
  const retry = useAction(() => api.post(`servers/${sid}/retry`), { success: "Trying again", invalidate: [["server", sid], ["server-log", sid]] });
  const collect = useAction(() => api.post(`servers/${sid}/collect`), { success: "Sampling now", invalidate: [["metrics", sid]] });
  const remove = useAction(() => api.del(`servers/${sid}`, { confirm: server.data?.name ?? "" }), { success: "Deleting the server", onSuccess: () => router.push("/servers") });

  if (server.isLoading || !server.data) return <PageLoader />;
  const s = server.data;
  const admin = me.data?.role === "admin" || me.data?.role === "owner";
  const busy = isActive(s.status);
  const points = metrics.data?.points ?? [];
  const latest = points[points.length - 1];

  return (
    <div className="space-y-6">
      <div>
        <Link href="/servers" className="mb-3 inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground"><ChevronLeft className="h-4 w-4" /> Servers</Link>
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="flex items-center gap-4">
            <ProviderLogo kind={s.provider} size={44} />
            <div>
              <div className="flex items-center gap-3">
                <h1 className="text-2xl font-semibold tracking-tight">{s.name}</h1>
                <StatusBadge status={s.status} />
                {s.simulated && <Badge>demo</Badge>}
              </div>
              <div className="mt-1 text-sm text-muted-foreground">{s.provider_label}{s.region ? ` · ${s.region}` : ""}{s.size ? ` · ${s.size}` : ""}{Number(s.price_monthly) ? ` · ${money(s.price_monthly)}` : ""}</div>
            </div>
          </div>
          {admin && (
            <div className="flex flex-wrap gap-2">
              {s.managed && <Button variant="outline" onClick={() => setResizing(true)} disabled={s.status !== "ready"}><Maximize2 className="h-4 w-4" /> Resize</Button>}
              <Button variant="outline" onClick={() => setConfirm("reboot")} disabled={busy}><Power className="h-4 w-4" /> Reboot</Button>
              <Button variant="danger-soft" onClick={() => setConfirm("delete")} disabled={busy}><Trash2 className="h-4 w-4" /></Button>
            </div>
          )}
        </div>
      </div>

      {(busy || s.status === "error") && (
        <Card>
          <CardHeader
            title={s.status === "error" ? "Setup stopped" : s.status_message || s.status_label}
            description={s.status === "error" ? s.error : "This page updates on its own. You can leave it: Orbit carries on."}
            action={s.status === "error" && admin && <Button size="sm" onClick={() => retry.mutate()} loading={retry.isPending}><RefreshCw className="h-3.5 w-3.5" /> Try again</Button>}
          />
          <CardBody><ProvisionLog id={sid} active={busy} /></CardBody>
        </Card>
      )}
      {s.status === "unreachable" && (
        <Callout tone="error" title="Orbit cannot reach this server over SSH" action={admin && <Button size="sm" variant="outline" onClick={() => retry.mutate()}>Check again</Button>}>
          Is it powered on? Was port {s.ssh_port} closed, or Orbit’s key removed from authorized_keys? Your containers may still be running.
        </Callout>
      )}

      <div className="grid gap-6 lg:grid-cols-3">
        <div className="space-y-6 lg:col-span-2">
          {(s.status === "ready" || s.status === "unreachable") && (
            <Card>
              <CardHeader
                title="Usage"
                icon={<Cpu className="h-4 w-4" />}
                description={latest ? `Load ${latest.load} · ${bytes(latest.memory_used)} of ${bytes(latest.memory_total)} RAM · ${bytes(latest.disk_used)} of ${bytes(latest.disk_total)} disk` : "Sampled every minute."}
                action={<><Segmented value={range} onChange={setRange} options={["1h", "6h", "24h", "7d"].map((r) => ({ value: r as typeof range, label: r }))} /><Button variant="ghost" size="icon" onClick={() => collect.mutate()} title="Sample now"><RefreshCw className="h-3.5 w-3.5" /></Button></>}
              />
              <CardBody>
                <AreaChart
                  times={points.map((p) => p.t)}
                  series={[
                    { key: "cpu", label: "CPU", color: "hsl(248 90% 66%)", values: points.map((p) => p.cpu) },
                    { key: "memory", label: "Memory", color: "hsl(190 85% 50%)", values: points.map((p) => p.memory) },
                    { key: "disk", label: "Disk", color: "hsl(38 92% 55%)", values: points.map((p) => p.disk) },
                  ]}
                  height={180}
                />
                <div className="mt-3 flex gap-4 text-xs text-muted-foreground">
                  <span className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-full" style={{ background: "hsl(248 90% 66%)" }} /> CPU</span>
                  <span className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-full" style={{ background: "hsl(190 85% 50%)" }} /> Memory</span>
                  <span className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-full" style={{ background: "hsl(38 92% 55%)" }} /> Disk</span>
                </div>
              </CardBody>
            </Card>
          )}

          {(metrics.data?.containers ?? []).length > 0 && (
            <Card>
              <CardHeader title="Containers" description={`${metrics.data!.containers.length} on this machine`} />
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead className="text-left text-xs text-muted-foreground">
                    <tr><th className="px-5 py-2 font-medium">Service</th><th className="px-2 py-2 font-medium">Container</th><th className="px-2 py-2 font-medium">CPU</th><th className="px-2 py-2 font-medium">Mem</th><th className="px-5 py-2 font-medium">Status</th></tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {metrics.data!.containers.map((c) => (
                      <tr key={c.name}>
                        <td className="px-5 py-2 font-medium">{c.service || "—"}</td>
                        <td className="px-2 py-2 font-mono text-xs text-muted-foreground">{c.name}</td>
                        <td className="px-2 py-2 tabular-nums">{c.cpu.toFixed(1)}%</td>
                        <td className="px-2 py-2 tabular-nums">{c.mem.toFixed(1)}%</td>
                        <td className="px-5 py-2 text-xs"><span className={c.state === "running" ? "text-success" : "text-danger"}>●</span> {c.status}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Card>
          )}

          <Firewall id={sid} rules={s.firewall} sshPort={s.ssh_port} editable={admin && s.status === "ready"} />
        </div>

        <div className="space-y-6">
          <Card>
            <CardHeader title="Details" />
            <CardBody className="space-y-3">
              {s.ipv4 && <div><div className="mb-1 text-xs text-muted-foreground">IPv4</div><CopyField value={s.ipv4} /></div>}
              {s.ipv4 && !s.simulated && <div><div className="mb-1 flex items-center gap-1 text-xs text-muted-foreground"><Terminal className="h-3 w-3" /> SSH</div><CopyField value={`ssh ${s.ssh_port !== 22 ? `-p ${s.ssh_port} ` : ""}${s.ssh_user}@${s.ipv4}`} /></div>}
              <div className="divide-y divide-border">
                {s.vcpus > 0 && <Row label="Resources">{s.vcpus} vCPU · {s.memory_gb} GB · {s.disk_gb} GB</Row>}
                {s.os_name && <Row label="System">{s.os_name}</Row>}
                {s.docker_version && <Row label="Docker">{s.docker_version}</Row>}
                {s.provider_id && <Row label="Provider ID" mono>{s.provider_id}</Row>}
                <Row label="Created">{dateTime(s.created_at)}</Row>
                <Row label="Last seen">{timeAgo(s.last_seen_at)}</Row>
              </div>
            </CardBody>
          </Card>
          {latest && (
            <Card>
              <CardBody className="space-y-3">
                <Meter label="CPU now" value={latest.cpu} />
                <Meter label="Memory" value={latest.memory} />
                <Meter label="Disk" value={latest.disk} detail={latest.disk > 80 ? "· clean images or resize" : undefined} />
              </CardBody>
            </Card>
          )}
          <Card>
            <CardHeader title="Running here" />
            <CardBody className="space-y-2">
              {s.environments.length === 0 && <p className="text-sm text-muted-foreground">Nothing yet. <Link href="/new" className="text-primary hover:underline">Deploy a project</Link></p>}
              {s.environments.map((e) => (
                <Link key={e.id} href={`/projects/${e.project_id}?env=${e.id}`} className="flex items-center justify-between rounded-lg bg-subtle px-3 py-2 text-sm hover:bg-muted">
                  <span className="font-medium">{e.project}</span><span className="text-muted-foreground">{e.name}</span>
                </Link>
              ))}
            </CardBody>
          </Card>
        </div>
      </div>

      <Dialog
        open={resizing}
        onClose={() => setResizing(false)}
        size="xl"
        title={`Resize ${s.name}`}
        description={
          s.provider === "ovh"
            ? "OVHcloud restarts the server with the new size (a few minutes). Containers come back on their own. The disk grows with it: you cannot go back to a smaller size afterwards."
            : "The server powers off, changes size and starts again (a few minutes). Containers come back on their own. The disk is kept, so you can size back down later."
        }
        footer={<Button onClick={() => resize.mutate()} loading={resize.isPending} disabled={!newSize || newSize === s.size}>Resize to {newSize || "…"}</Button>}
      >
        <SizePicker sizes={sizes.data ?? []} value={newSize || s.size} onChange={setNewSize} loading={sizes.isLoading} minDisk={s.disk_gb} />
      </Dialog>
      <ConfirmDialog open={confirm === "reboot"} onClose={() => setConfirm(null)} onConfirm={() => reboot.mutate()} loading={reboot.isPending} title={`Reboot ${s.name}?`} actionLabel="Reboot" tone="primary">
        Every app on it is offline for about a minute.
      </ConfirmDialog>
      <ConfirmDialog open={confirm === "delete"} onClose={() => setConfirm(null)} onConfirm={() => remove.mutate()} loading={remove.isPending} title={`Delete ${s.name}?`} confirmText={s.name} actionLabel="Delete server">
        {s.managed ? "The machine and its disk are destroyed at the provider. Download what you need first." : "Orbit forgets this server; the machine itself is left as is."}
        {s.environments.length > 0 && <Callout tone="error" className="mt-3">Move or delete its {s.environments.length} environment(s) first.</Callout>}
      </ConfirmDialog>
    </div>
  );
}

export default function ServerPage() {
  return (
    <Suspense fallback={<PageLoader />}>
      <ServerView />
    </Suspense>
  );
}
