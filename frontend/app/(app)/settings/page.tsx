"use client";

import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { Bell, KeyRound, Plus, Send, ShieldCheck, Trash2, User as UserIcon, Users } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader, PageHeader } from "@/components/ui/card";
import { CopyField } from "@/components/ui/code";
import { Dialog } from "@/components/ui/dialog";
import { Callout, PageLoader } from "@/components/ui/feedback";
import { Field, Input, Select, Switch } from "@/components/ui/form";
import { Badge } from "@/components/ui/status";
import { Tabs } from "@/components/ui/tabs";
import { api } from "@/lib/api/browser";
import type { Invite, NotificationChannel, Role, User } from "@/lib/api/types";
import { useAction, useChannels, useInvites, useMe, useMembers } from "@/lib/hooks";
import { timeAgo } from "@/lib/format";
import { useQuery } from "@tanstack/react-query";

const ROLES: { id: Role; label: string; text: string }[] = [
  { id: "viewer", label: "Viewer", text: "Sees everything, changes nothing." },
  { id: "developer", label: "Developer", text: "Deploys, edits variables, scales, restarts." },
  { id: "admin", label: "Admin", text: "Servers, clouds, backups and restores, invitations." },
  { id: "owner", label: "Owner", text: "Everything, including roles." },
];

function Profile({ me }: { me: User }) {
  const [name, setName] = useState(me.name);
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const save = useAction(() => api.patch("auth/me", { name, current_password: current, new_password: next }), {
    success: next ? "Password changed: other browsers were signed out" : "Saved",
    invalidate: [["me"]],
    onSuccess: () => { setCurrent(""); setNext(""); },
  });
  return (
    <Card>
      <CardHeader title="Profile" action={<Button size="sm" onClick={() => save.mutate()} loading={save.isPending}>Save</Button>} />
      <CardBody className="grid gap-4 md:grid-cols-2">
        <Field label="Name"><Input value={name} onChange={(e) => setName(e.target.value)} /></Field>
        <Field label="E-mail"><Input value={me.email} disabled /></Field>
        <Field label="Current password" optional><Input type="password" value={current} onChange={(e) => setCurrent(e.target.value)} autoComplete="current-password" /></Field>
        <Field label="New password" hint="12 characters or more." optional><Input type="password" value={next} onChange={(e) => setNext(e.target.value)} autoComplete="new-password" /></Field>
      </CardBody>
    </Card>
  );
}

function Security({ me }: { me: User }) {
  const [enrol, setEnrol] = useState<{ secret: string; qr_svg: string } | null>(null);
  const [code, setCode] = useState("");
  const [disabling, setDisabling] = useState(false);
  const sessions = useQuery({ queryKey: ["sessions"], queryFn: () => api.get<{ id: number; created_at: string; last_used_at: string; ip: string | null; user_agent: string; current: boolean }[]>("auth/sessions") });
  const start = useAction(() => api.post<{ secret: string; qr_svg: string }>("auth/mfa/enroll"), { onSuccess: (r) => setEnrol(r) });
  const confirm = useAction(() => api.post("auth/mfa/confirm", { code }), { success: "Two-factor authentication is on", invalidate: [["me"]], onSuccess: () => { setEnrol(null); setCode(""); } });
  const disable = useAction(() => api.post("auth/mfa/disable", { code }), { success: "Two-factor authentication is off", invalidate: [["me"]], onSuccess: () => { setDisabling(false); setCode(""); } });
  return (
    <div className="space-y-6">
      <Card>
        <CardHeader
          title="Two-factor authentication"
          icon={<ShieldCheck className="h-4 w-4" />}
          description="A code from an authenticator app (1Password, Google Authenticator, Authy…) at every sign-in."
          action={me.totp_enabled ? <Badge tone="success">On</Badge> : <Badge tone="warning">Off</Badge>}
        />
        <CardBody>
          {me.totp_enabled ? (
            <Button variant="danger-soft" size="sm" onClick={() => setDisabling(true)}>Turn off</Button>
          ) : (
            <>
              <Callout tone="warning" className="mb-4">Orbit can create servers and read your secrets. Protect it with a second factor.</Callout>
              <Button size="sm" onClick={() => start.mutate()} loading={start.isPending}><KeyRound className="h-3.5 w-3.5" /> Set up</Button>
            </>
          )}
        </CardBody>
      </Card>
      <Card>
        <CardHeader title="Signed-in browsers" />
        <div className="divide-y divide-border">
          {(sessions.data ?? []).map((s) => (
            <div key={s.id} className="flex items-center gap-3 px-5 py-2.5 text-sm">
              <span className="min-w-0 flex-1 truncate text-muted-foreground">{s.user_agent || "Unknown browser"}</span>
              <span className="font-mono text-xs text-muted-foreground">{s.ip}</span>
              <span className="text-xs text-muted-foreground">{timeAgo(s.last_used_at)}</span>
              {s.current && <Badge tone="primary">this one</Badge>}
            </div>
          ))}
        </div>
      </Card>
      <Dialog open={enrol !== null} onClose={() => setEnrol(null)} title="Scan with your authenticator app" footer={<Button onClick={() => confirm.mutate()} loading={confirm.isPending} disabled={code.length < 6}>Confirm</Button>}>
        {enrol && (
          <div className="space-y-4">
            <div className="mx-auto w-48 overflow-hidden rounded-xl bg-white p-2" dangerouslySetInnerHTML={{ __html: enrol.qr_svg }} />
            <div><div className="mb-1 text-xs text-muted-foreground">Or type this key</div><CopyField value={enrol.secret} /></div>
            <Field label="Then enter the 6-digit code it shows"><Input value={code} onChange={(e) => setCode(e.target.value)} inputMode="numeric" className="font-mono tracking-[0.3em]" maxLength={7} autoFocus /></Field>
          </div>
        )}
      </Dialog>
      <Dialog open={disabling} onClose={() => setDisabling(false)} title="Turn off two-factor authentication" footer={<Button variant="danger" onClick={() => disable.mutate()} loading={disable.isPending} disabled={code.length < 6}>Turn off</Button>}>
        <Field label="A current code from your app"><Input value={code} onChange={(e) => setCode(e.target.value)} inputMode="numeric" className="font-mono tracking-[0.3em]" maxLength={7} autoFocus /></Field>
      </Dialog>
    </div>
  );
}

function Team({ me }: { me: User }) {
  const members = useMembers();
  const admin = me.role === "admin" || me.role === "owner";
  const invites = useInvites(admin);
  const [inviting, setInviting] = useState(false);
  const [form, setForm] = useState<{ email: string; role: Role }>({ email: "", role: "developer" });
  const [link, setLink] = useState<string | null>(null);
  const invite = useAction(() => api.post<Invite>("team/invites", form), {
    invalidate: [["invites"]],
    onSuccess: (i) => setLink(`${window.location.origin}/invite?token=${i.token}`),
  });
  const setRole = useAction(({ id, role }: { id: number; role: Role }) => api.patch(`team/members/${id}`, { role }), { success: "Role changed", invalidate: [["members"]] });
  const removeMember = useAction((id: number) => api.del(`team/members/${id}`), { success: "Removed from the team", invalidate: [["members"]] });
  const revoke = useAction((id: number) => api.del(`team/invites/${id}`), { success: "Invitation revoked", invalidate: [["invites"]] });

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader title="Members" action={admin && <Button size="sm" onClick={() => { setInviting(true); setLink(null); setForm({ email: "", role: "developer" }); }}><Plus className="h-3.5 w-3.5" /> Invite</Button>} />
        <div className="divide-y divide-border">
          {(members.data ?? []).filter((m) => m.is_active).map((m) => (
            <div key={m.id} className="flex flex-wrap items-center gap-3 px-5 py-3">
              <div className="grid h-8 w-8 place-items-center rounded-full bg-muted text-xs font-semibold">{m.display_name.slice(0, 2).toUpperCase()}</div>
              <div className="min-w-0 flex-1">
                <div className="text-sm font-medium">{m.display_name} {m.id === me.id && <span className="text-muted-foreground">(you)</span>}</div>
                <div className="text-xs text-muted-foreground">{m.email} · seen {timeAgo(m.last_seen_at)} {m.totp_enabled && "· 2FA"}</div>
              </div>
              {me.role === "owner" && m.id !== me.id ? (
                <>
                  <Select value={m.role} onChange={(e) => setRole.mutate({ id: m.id, role: e.target.value as Role })} className="h-8 w-32 text-xs">
                    {ROLES.map((r) => <option key={r.id} value={r.id}>{r.label}</option>)}
                  </Select>
                  <button onClick={() => removeMember.mutate(m.id)} className="rounded p-1.5 text-muted-foreground hover:bg-danger-soft hover:text-danger" aria-label="Remove"><Trash2 className="h-3.5 w-3.5" /></button>
                </>
              ) : (
                <Badge className="capitalize">{m.role}</Badge>
              )}
            </div>
          ))}
        </div>
      </Card>
      {admin && (invites.data ?? []).length > 0 && (
        <Card>
          <CardHeader title="Pending invitations" />
          <div className="divide-y divide-border">
            {invites.data!.map((i) => (
              <div key={i.id} className="flex items-center gap-3 px-5 py-2.5 text-sm">
                <span className="flex-1">{i.email}</span>
                <Badge className="capitalize">{i.role}</Badge>
                <span className="text-xs text-muted-foreground">expires {timeAgo(i.expires_at)}</span>
                <button onClick={() => revoke.mutate(i.id)} className="text-xs text-muted-foreground hover:text-danger">Revoke</button>
              </div>
            ))}
          </div>
        </Card>
      )}
      <Card>
        <CardHeader title="Roles" />
        <div className="grid gap-px bg-border sm:grid-cols-2">
          {ROLES.map((r) => <div key={r.id} className="bg-card px-5 py-3"><div className="text-sm font-medium">{r.label}</div><div className="text-xs text-muted-foreground">{r.text}</div></div>)}
        </div>
      </Card>
      <Dialog
        open={inviting}
        onClose={() => setInviting(false)}
        title={link ? "Send this link" : "Invite a teammate"}
        description={link ? "Shown once, valid 72 hours, single use. Orbit sends no e-mail: share it yourself." : undefined}
        footer={!link && <Button onClick={() => invite.mutate()} loading={invite.isPending} disabled={!form.email}>Create invitation</Button>}
      >
        {link ? (
          <CopyField value={link} />
        ) : (
          <div className="space-y-4">
            <Field label="E-mail"><Input type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} autoFocus /></Field>
            <Field label="Role">
              <Select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value as Role })}>
                {ROLES.filter((r) => r.id !== "owner").map((r) => <option key={r.id} value={r.id}>{r.label}: {r.text}</option>)}
              </Select>
            </Field>
          </div>
        )}
      </Dialog>
    </div>
  );
}

function Notifications({ me }: { me: User }) {
  const channels = useChannels();
  const admin = me.role === "admin" || me.role === "owner";
  const [form, setForm] = useState<{ name: string; kind: NotificationChannel["kind"]; url: string; events: string[] } | null>(null);
  const create = useAction(() => api.post("notifications/channels", form), { success: "Channel added", invalidate: [["channels"]], onSuccess: () => setForm(null) });
  const test = useAction((id: number) => api.post(`notifications/channels/${id}/test`), { success: "Test message sent" });
  const toggle = useAction((c: NotificationChannel) => api.patch(`notifications/channels/${c.id}`, { enabled: !c.enabled }), { invalidate: [["channels"]] });
  const remove = useAction((id: number) => api.del(`notifications/channels/${id}`), { success: "Removed", invalidate: [["channels"]] });
  const events = channels.data?.events ?? {};
  return (
    <Card>
      <CardHeader
        title="Notifications"
        icon={<Bell className="h-4 w-4" />}
        description="Slack, Discord or any webhook: failed deployments, failed backups, servers that stop answering."
        action={admin && <Button size="sm" onClick={() => setForm({ name: "Team chat", kind: "slack", url: "", events: ["deployment.failed", "deployment.rolled_back", "backup.failed", "server.unreachable", "server.error"] })}><Plus className="h-3.5 w-3.5" /> Add</Button>}
      />
      <div className="divide-y divide-border">
        {(channels.data?.channels ?? []).length === 0 && <div className="px-5 py-8 text-center text-sm text-muted-foreground">No channel yet.</div>}
        {(channels.data?.channels ?? []).map((c) => (
          <div key={c.id} className="flex flex-wrap items-center gap-3 px-5 py-3">
            <div className="min-w-0 flex-1">
              <div className="text-sm font-medium">{c.name} <span className="text-muted-foreground capitalize">· {c.kind}</span></div>
              <div className="text-xs text-muted-foreground">{c.events.length} events{c.last_error && <span className="text-danger"> · last error: {c.last_error}</span>}</div>
            </div>
            {admin && (
              <>
                <Switch checked={c.enabled} onChange={() => toggle.mutate(c)} />
                <Button size="xs" variant="ghost" onClick={() => test.mutate(c.id)}><Send className="h-3 w-3" /> Test</Button>
                <button onClick={() => remove.mutate(c.id)} className="rounded p-1.5 text-muted-foreground hover:bg-danger-soft hover:text-danger" aria-label="Remove"><Trash2 className="h-3.5 w-3.5" /></button>
              </>
            )}
          </div>
        ))}
      </div>
      <Dialog open={form !== null} onClose={() => setForm(null)} size="lg" title="Add a notification channel" footer={<Button onClick={() => create.mutate()} loading={create.isPending} disabled={!form?.url}>Add</Button>}>
        {form && (
          <div className="space-y-4">
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Name"><Input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
              <Field label="Type">
                <Select value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value as NotificationChannel["kind"] })}>
                  <option value="slack">Slack (incoming webhook)</option>
                  <option value="discord">Discord (channel webhook)</option>
                  <option value="webhook">Webhook (JSON POST)</option>
                </Select>
              </Field>
            </div>
            <Field label="Webhook URL" hint={form.kind === "slack" ? "Slack: Apps → Incoming Webhooks → Add to a channel." : form.kind === "discord" ? "Discord: channel settings → Integrations → Webhooks." : "Receives {event, level, message, url}."}>
              <Input value={form.url} onChange={(e) => setForm({ ...form, url: e.target.value })} className="font-mono text-xs" placeholder="https://hooks.slack.com/services/…" />
            </Field>
            <div className="grid gap-2 sm:grid-cols-2">
              {Object.entries(events).map(([k, label]) => (
                <label key={k} className="flex items-center gap-2 text-sm">
                  <input type="checkbox" className="accent-[hsl(var(--primary))]" checked={form.events.includes(k)} onChange={(e) => setForm({ ...form, events: e.target.checked ? [...form.events, k] : form.events.filter((x) => x !== k) })} />
                  {label}
                </label>
              ))}
            </div>
          </div>
        )}
      </Dialog>
    </Card>
  );
}

function SettingsView() {
  const me = useMe();
  const params = useSearchParams();
  const [tab, setTab] = useState(params.get("tab") ?? "profile");
  useEffect(() => {
    if (params.get("tab")) setTab(params.get("tab")!);
  }, [params]);
  if (!me.data) return <PageLoader />;
  return (
    <>
      <PageHeader title="Settings" />
      <Tabs
        className="mb-6"
        value={tab}
        onChange={setTab}
        items={[
          { id: "profile", label: "Profile", icon: <UserIcon className="h-4 w-4" /> },
          { id: "security", label: "Security", icon: <ShieldCheck className="h-4 w-4" />, dot: me.data.totp_enabled ? undefined : "warning" },
          { id: "team", label: "Team", icon: <Users className="h-4 w-4" /> },
          { id: "notifications", label: "Notifications", icon: <Bell className="h-4 w-4" /> },
        ]}
      />
      <div className="animate-rise" key={tab}>
        {tab === "profile" && <Profile me={me.data} />}
        {tab === "security" && <Security me={me.data} />}
        {tab === "team" && <Team me={me.data} />}
        {tab === "notifications" && <Notifications me={me.data} />}
      </div>
    </>
  );
}

export default function SettingsPage() {
  return (
    <Suspense fallback={<PageLoader />}>
      <SettingsView />
    </Suspense>
  );
}
