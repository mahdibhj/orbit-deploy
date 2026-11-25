"use client";

import Link from "next/link";
import { useState } from "react";
import { Bot, Gauge, Lightbulb, Lock, Minus, Plus, ServerCog } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { Meter } from "@/components/ui/chart";
import { Dialog } from "@/components/ui/dialog";
import { Callout, Skeleton } from "@/components/ui/feedback";
import { Field, Input, Select, Switch } from "@/components/ui/form";
import { Badge } from "@/components/ui/status";
import { api } from "@/lib/api/browser";
import type { AutoscaleRule, Environment, Service } from "@/lib/api/types";
import { useAction, useScaling } from "@/lib/hooks";
import { timeAgo } from "@/lib/format";

function Stepper({ value, onChange, max, disabled }: { value: number; onChange: (v: number) => void; max: number; disabled?: boolean }) {
  return (
    <div className="inline-flex items-center rounded-lg border border-border">
      <button className="grid h-8 w-8 place-items-center text-muted-foreground hover:text-foreground disabled:opacity-40" disabled={disabled || value <= 1} onClick={() => onChange(value - 1)} aria-label="Fewer"><Minus className="h-3.5 w-3.5" /></button>
      <span className="w-8 text-center text-sm font-semibold tabular-nums">{value}</span>
      <button className="grid h-8 w-8 place-items-center text-muted-foreground hover:text-foreground disabled:opacity-40" disabled={disabled || value >= max} onClick={() => onChange(value + 1)} aria-label="More"><Plus className="h-3.5 w-3.5" /></button>
    </div>
  );
}

const DEFAULT_RULE = { metric: "cpu", scale_up_above: 70, scale_down_below: 20, min_replicas: 1, max_replicas: 4, sustained_minutes: 3, cooldown_minutes: 5, enabled: true } as const;

export function ScalingTab({ env }: { env: Environment }) {
  const view = useScaling(env.id);
  const [ruleFor, setRuleFor] = useState<{ service: Service; rule: Partial<AutoscaleRule> } | null>(null);
  const scale = useAction(({ service, replicas }: { service: string; replicas: number }) => api.post(`environments/${env.id}/scaling`, { service, replicas }), {
    success: "Scaling… the new copies start in a few seconds",
    invalidate: [["scaling", env.id], ["project"]],
  });
  const saveRule = useAction(
    (r: Partial<AutoscaleRule>) => (r.id ? api.patch(`scaling/rules/${r.id}`, r) : api.post("scaling/rules", { ...r, environment: env.id })),
    { success: "Autoscaling saved", invalidate: [["scaling", env.id]], onSuccess: () => setRuleFor(null) },
  );

  if (view.isLoading || !view.data) return <Skeleton className="h-64" />;
  const v = view.data;
  const recommendation = v.events.find((e) => e.kind === "recommendation");

  return (
    <div className="grid gap-6 lg:grid-cols-3">
      <div className="space-y-6 lg:col-span-2">
        {!env.current && <Callout tone="info">Deploy once: Orbit then knows the services of this stack and can scale them.</Callout>}
        {recommendation && (
          <Callout tone="warning" title="The server is the bottleneck" action={v.server.id && <Link href={`/servers/${v.server.id}?resize=1`} className="text-sm font-medium text-warning hover:underline">Resize →</Link>}>
            {recommendation.reason}
          </Callout>
        )}
        <Card>
          <CardHeader title="Copies per service" icon={<Gauge className="h-4 w-4" />} description="Stateless services can run several copies on the server; the proxy shares requests between them." />
          <div className="divide-y divide-border">
            {v.services.map((s) => {
              const rule = v.rules.find((r) => r.service === s.name);
              return (
                <div key={s.name} className="flex flex-wrap items-center gap-3 px-5 py-3">
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2 text-sm font-medium">
                      {s.name}
                      {rule?.enabled && <Badge tone="primary"><Bot className="h-3 w-3" /> auto {rule.min_replicas}–{rule.max_replicas}</Badge>}
                    </div>
                    <div className="mt-0.5 text-xs text-muted-foreground">
                      {s.scalable ? (s.cpu_per_copy != null ? `${s.cpu_per_copy}% CPU per copy (10 min)` : "No load data yet") : s.reason}
                    </div>
                  </div>
                  {s.scalable ? (
                    <>
                      <Button size="xs" variant="ghost" onClick={() => setRuleFor({ service: s, rule: rule ?? { ...DEFAULT_RULE, service: s.name } })}><Bot className="h-3.5 w-3.5" /> Auto</Button>
                      <Stepper value={s.replicas} max={v.max_replicas} disabled={!env.current || scale.isPending} onChange={(replicas) => scale.mutate({ service: s.name, replicas })} />
                    </>
                  ) : (
                    <span className="flex items-center gap-1.5 text-xs text-muted-foreground"><Lock className="h-3.5 w-3.5" /> 1 copy</span>
                  )}
                </div>
              );
            })}
          </div>
        </Card>
        <Card>
          <CardHeader title="History" />
          {v.events.length === 0 ? (
            <div className="px-5 py-8 text-center text-sm text-muted-foreground">No scaling yet.</div>
          ) : (
            <div className="divide-y divide-border">
              {v.events.map((e) => (
                <div key={e.id} className="flex items-start gap-3 px-5 py-2.5 text-sm">
                  {e.kind === "recommendation" ? <Lightbulb className="mt-0.5 h-4 w-4 text-warning" /> : e.automatic ? <Bot className="mt-0.5 h-4 w-4 text-primary" /> : <Gauge className="mt-0.5 h-4 w-4 text-muted-foreground" />}
                  <div className="min-w-0 flex-1">
                    {e.kind === "replicas" ? <><b>{e.service}</b> {e.from_replicas} → {e.to_replicas} <span className="text-muted-foreground">· {e.reason}</span></> : e.reason}
                    <div className="text-xs text-muted-foreground">{e.actor_name ?? (e.automatic ? "Autoscaling" : "")} · {timeAgo(e.created_at)} {e.status === "failed" && <span className="text-danger">· failed</span>}</div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>

      <div className="space-y-6">
        <Card>
          <CardHeader title={v.server.name ?? "Server"} icon={<ServerCog className="h-4 w-4" />} description={`${v.server.size ?? ""} · ${v.server.vcpus} vCPU · ${v.server.memory_gb} GB`} />
          <CardBody className="space-y-4">
            <Meter label="CPU (10 min avg)" value={v.server.cpu} />
            <Meter label="Memory (10 min avg)" value={v.server.memory} />
            <p className="text-xs text-muted-foreground">More copies help when each copy is busy and the machine has room. When the machine itself is full, a bigger server is what helps (and the only way to grow a database).</p>
            {v.server.id && v.server.managed && <Link href={`/servers/${v.server.id}?resize=1`} className="block"><Button variant="outline" className="w-full">Resize the server</Button></Link>}
          </CardBody>
        </Card>
      </div>

      <Dialog
        open={ruleFor !== null}
        onClose={() => setRuleFor(null)}
        title={`Autoscale ${ruleFor?.service.name}`}
        description="Orbit adds a copy when each copy stays busy, and removes one when they idle. One step at a time, with a cooldown."
        footer={ruleFor && <Button onClick={() => saveRule.mutate(ruleFor.rule)} loading={saveRule.isPending}>Save</Button>}
      >
        {ruleFor && (
          <div className="space-y-4">
            <Switch checked={ruleFor.rule.enabled ?? true} onChange={(enabled) => setRuleFor({ ...ruleFor, rule: { ...ruleFor.rule, enabled } })} label="Enabled" />
            <Field label="Measure">
              <Select value={ruleFor.rule.metric} onChange={(e) => setRuleFor({ ...ruleFor, rule: { ...ruleFor.rule, metric: e.target.value as "cpu" | "memory" } })}>
                <option value="cpu">CPU per copy</option>
                <option value="memory">Memory per copy</option>
              </Select>
            </Field>
            <div className="grid grid-cols-2 gap-3">
              <Field label="Add a copy above" hint="%"><Input type="number" value={ruleFor.rule.scale_up_above} onChange={(e) => setRuleFor({ ...ruleFor, rule: { ...ruleFor.rule, scale_up_above: Number(e.target.value) } })} /></Field>
              <Field label="Remove one below" hint="%"><Input type="number" value={ruleFor.rule.scale_down_below} onChange={(e) => setRuleFor({ ...ruleFor, rule: { ...ruleFor.rule, scale_down_below: Number(e.target.value) } })} /></Field>
              <Field label="Minimum copies"><Input type="number" min={1} value={ruleFor.rule.min_replicas} onChange={(e) => setRuleFor({ ...ruleFor, rule: { ...ruleFor.rule, min_replicas: Number(e.target.value) } })} /></Field>
              <Field label="Maximum copies"><Input type="number" min={1} value={ruleFor.rule.max_replicas} onChange={(e) => setRuleFor({ ...ruleFor, rule: { ...ruleFor.rule, max_replicas: Number(e.target.value) } })} /></Field>
              <Field label="For at least" hint="minutes"><Input type="number" min={1} value={ruleFor.rule.sustained_minutes} onChange={(e) => setRuleFor({ ...ruleFor, rule: { ...ruleFor.rule, sustained_minutes: Number(e.target.value) } })} /></Field>
              <Field label="Then wait" hint="minutes (cooldown)"><Input type="number" min={1} value={ruleFor.rule.cooldown_minutes} onChange={(e) => setRuleFor({ ...ruleFor, rule: { ...ruleFor.rule, cooldown_minutes: Number(e.target.value) } })} /></Field>
            </div>
          </div>
        )}
      </Dialog>
    </div>
  );
}
