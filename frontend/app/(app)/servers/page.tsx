"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { Plus, Server as ServerIcon } from "lucide-react";
import { AddServerDialog } from "@/components/domain/add-server";
import { ProviderLogo } from "@/components/domain/provider-connect";
import { Button } from "@/components/ui/button";
import { Card, PageHeader } from "@/components/ui/card";
import { Meter } from "@/components/ui/chart";
import { EmptyState, PageLoader } from "@/components/ui/feedback";
import { Badge, StatusBadge } from "@/components/ui/status";
import { useMe, useServers } from "@/lib/hooks";
import { money, timeAgo } from "@/lib/format";

function ServersView() {
  const servers = useServers();
  const me = useMe();
  const params = useSearchParams();
  const [adding, setAdding] = useState(false);
  useEffect(() => {
    if (params.get("add")) setAdding(true);
  }, [params]);
  const canAdd = me.data?.role === "admin" || me.data?.role === "owner";
  if (servers.isLoading) return <PageLoader />;
  const list = servers.data ?? [];
  const total = list.reduce((sum, s) => sum + Number(s.price_monthly), 0);

  return (
    <>
      <PageHeader
        title="Servers"
        description={list.length ? `${list.length} server${list.length > 1 ? "s" : ""} · ${money(total)} in total` : "The machines your apps run on."}
        actions={canAdd && <Button onClick={() => setAdding(true)}><Plus className="h-4 w-4" /> Add server</Button>}
      />
      {list.length === 0 ? (
        <EmptyState icon={<ServerIcon className="h-5 w-5" />} title="No server yet" action={canAdd && <Button onClick={() => setAdding(true)}>Add your first server</Button>}>
          Create one on Hetzner, DigitalOcean, AWS or OVHcloud in a few clicks, bring your own, or try the free demo cloud.
        </EmptyState>
      ) : (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {list.map((s) => (
            <Link key={s.id} href={`/servers/${s.id}`}>
              <Card className="h-full p-5 transition-all hover:border-input hover:shadow-pop">
                <div className="flex items-start gap-3">
                  <ProviderLogo kind={s.provider} size={36} />
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2 truncate font-semibold">{s.name} {s.simulated && <Badge>demo</Badge>}</div>
                    <div className="truncate font-mono text-xs text-muted-foreground">{s.ipv4 ?? "no IP yet"} · {s.region || s.provider_label}</div>
                  </div>
                  <StatusBadge status={s.status} />
                </div>
                {s.status === "ready" || s.status === "unreachable" ? (
                  <div className="mt-5 space-y-3">
                    <Meter label="CPU" value={s.latest?.cpu} />
                    <Meter label="Memory" value={s.latest?.memory} />
                    <Meter label="Disk" value={s.latest?.disk} />
                  </div>
                ) : (
                  <div className="mt-5 text-sm text-muted-foreground">{s.status_message || s.status_label}</div>
                )}
                <div className="mt-5 flex items-center justify-between border-t border-border pt-3 text-xs text-muted-foreground">
                  <span>{s.vcpus ? `${s.vcpus} vCPU · ${s.memory_gb} GB` : s.provider_label}</span>
                  <span>{s.environments.length} env. · {Number(s.price_monthly) ? money(s.price_monthly) : `seen ${timeAgo(s.last_seen_at)}`}</span>
                </div>
              </Card>
            </Link>
          ))}
        </div>
      )}
      <AddServerDialog open={adding} onClose={() => setAdding(false)} />
    </>
  );
}

export default function ServersPage() {
  return (
    <Suspense fallback={<PageLoader />}>
      <ServersView />
    </Suspense>
  );
}
