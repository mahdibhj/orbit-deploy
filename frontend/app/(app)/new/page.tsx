"use client";

import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { ArrowLeft, ArrowRight, Check, CloudDownload, FolderGit2, Globe, KeyRound, Rocket, Server as ServerIcon, Terminal, Wand2 } from "lucide-react";
import { EnvFillTable } from "@/components/domain/env-fill";
import { ProviderConnect, ProviderLogo } from "@/components/domain/provider-connect";
import { RegionPicker, SizePicker } from "@/components/domain/size-picker";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { CodeBlock, CopyField } from "@/components/ui/code";
import { Callout } from "@/components/ui/feedback";
import { ChoiceCard, Field, Input, Select, Textarea } from "@/components/ui/form";
import { Badge } from "@/components/ui/status";
import { cn } from "@/components/ui/cn";
import { api } from "@/lib/api/browser";
import type { CloudAccount, FillRow, Project, ProviderKind } from "@/lib/api/types";
import { PROVIDERS, TEMPLATE_ICONS } from "@/lib/guides";
import { useProviders, useRegions, useServers, useSizes, useSSHKey, useTemplates } from "@/lib/hooks";
import { money } from "@/lib/format";
import { toast } from "@/lib/toast";

type Where = { mode: "server"; serverId: number } | { mode: "cloud"; accountId: number } | { mode: "connect"; kind: ProviderKind } | { mode: "custom" } | null;

const STEPS = [
  { title: "Where", icon: ServerIcon },
  { title: "Machine", icon: Terminal },
  { title: "App", icon: FolderGit2 },
  { title: "Settings", icon: KeyRound },
  { title: "Launch", icon: Rocket },
];

function rawUrl(repo: string, branch: string, path: string) {
  const m = repo.match(/github\.com[/:]([^/]+)\/([^/.]+?)(\.git)?$/);
  return m ? `https://raw.githubusercontent.com/${m[1]}/${m[2]}/${branch}/${path}` : null;
}

export default function NewProjectPage() {
  const router = useRouter();
  const [step, setStep] = useState(0);
  const [where, setWhere] = useState<Where>(null);
  const providers = useProviders();
  const servers = useServers();
  const templates = useTemplates();
  const sshKey = useSSHKey();

  const [machine, setMachine] = useState({ name: "web-1", region: "", size: "" });
  const [custom, setCustom] = useState({ name: "my-server", ipv4: "", ssh_user: "root", ssh_port: 22 });
  const [app, setApp] = useState({ name: "", repo_url: "", branch: "main", template: "django-next" });
  const [project, setProject] = useState<Project | null>(null);
  const [repoCheck, setRepoCheck] = useState<{ ok: boolean; message: string } | null>(null);
  const [envName, setEnvName] = useState("Production");
  const [domain, setDomain] = useState("");
  const [ciMode, setCiMode] = useState<"orbit" | "external" | "manual">("orbit");
  const [envText, setEnvText] = useState("");
  const [rows, setRows] = useState<FillRow[] | null>(null);
  const [busy, setBusy] = useState(false);

  const accountId = where?.mode === "cloud" ? where.accountId : null;
  const account = providers.data?.find((a) => a.id === accountId);
  const regions = useRegions(accountId);
  const sizes = useSizes(accountId, machine.region);
  const template = templates.data?.find((t) => t.id === app.template);
  const size = sizes.data?.find((s) => s.id === machine.size);
  const readyServers = (servers.data ?? []).filter((s) => s.status === "ready" || s.status === "provisioning" || s.status === "bootstrapping");

  useEffect(() => {
    if (regions.data?.length && !machine.region) setMachine((m) => ({ ...m, region: account?.default_region || regions.data[0].id }));
  }, [regions.data, machine.region, account]);
  useEffect(() => {
    if (sizes.data?.length && !sizes.data.some((s) => s.id === machine.size)) {
      setMachine((m) => ({ ...m, size: (sizes.data.find((s) => s.tier === "recommended") ?? sizes.data[0]).id }));
    }
  }, [sizes.data, machine.size]);
  useEffect(() => {
    if (!app.name && app.repo_url) {
      const guess = app.repo_url.split(/[/:]/).pop()?.replace(/\.git$/, "") ?? "";
      if (guess) setApp((a) => ({ ...a, name: guess.replace(/[-_]/g, " ").replace(/\b\w/g, (c) => c.toUpperCase()) }));
    }
  }, [app.repo_url, app.name]);

  const sshRepo = app.repo_url.startsWith("git@") || app.repo_url.startsWith("ssh://");
  const missing = (rows ?? []).filter((r) => r.status === "needs_input" && !r.value);

  const canNext = useMemo(() => {
    if (step === 0) return where !== null && where.mode !== "connect";
    if (step === 1) {
      if (where?.mode === "cloud") return Boolean(machine.name && machine.region && machine.size);
      if (where?.mode === "custom") return Boolean(custom.name && custom.ipv4);
      return true;
    }
    if (step === 2) return Boolean(app.name && (app.repo_url || where?.mode === "cloud" && account?.simulated) && app.branch);
    if (step === 3) return rows !== null || envText.trim() === "";
    return true;
  }, [step, where, machine, custom, app, rows, envText, account]);

  const next = async () => {
    if (step === 0 && where?.mode === "server") return setStep(2);
    if (step === 2 && !project && app.repo_url.startsWith("https://")) {
      // A private repository cannot be cloned over https:// by a server: switch to SSH + a deploy key before anything is created.
      setBusy(true);
      try {
        const probe = await api.post<{ visibility: string; ssh_url: string }>("projects/probe-repo", { repo_url: app.repo_url });
        if (probe.visibility === "private" && probe.ssh_url !== app.repo_url) {
          const created = await api.post<Project>("projects", { ...app, repo_url: probe.ssh_url, default_branch: app.branch });
          setApp({ ...app, repo_url: probe.ssh_url });
          setProject(created);
          toast.info("Private repository: add Orbit's deploy key", "Orbit switched to the SSH URL. Add the key below on GitHub, then check access.");
          return;
        }
      } catch (e) {
        toast.error(e instanceof Error ? e.message : "Could not check the repository.");
        return;
      } finally {
        setBusy(false);
      }
    }
    if (step === 2 && sshRepo && !project) {
      setBusy(true);
      try {
        const created = await api.post<Project>("projects", { ...app, default_branch: app.branch });
        setProject(created);
        toast.info("Add the deploy key to your repository", "Orbit needs read access to clone a private repository.");
      } catch (e) {
        toast.error(e instanceof Error ? e.message : "Could not create the project.");
      } finally {
        setBusy(false);
      }
      return;
    }
    setStep((s) => Math.min(s + 1, STEPS.length - 1));
  };
  const back = () => setStep((s) => (s === 2 && where?.mode === "server" ? 0 : Math.max(0, s - 1)));

  const checkRepo = async () => {
    if (!project) return;
    setBusy(true);
    try {
      const r = await api.post<{ branches: Record<string, string> }>(`projects/${project.id}/check-repo`);
      const names = Object.keys(r.branches);
      setRepoCheck({ ok: true, message: `Orbit can read the repository. Branches: ${names.slice(0, 6).join(", ")}${names.length > 6 ? "…" : ""}` });
    } catch (e) {
      setRepoCheck({ ok: false, message: e instanceof Error ? e.message : "Not reachable." });
    } finally {
      setBusy(false);
    }
  };

  const fetchExample = async () => {
    const url = rawUrl(app.repo_url, app.branch, template?.env_example ?? ".env.example");
    if (!url) return toast.error("Only public GitHub repositories can be read from here. Paste the file instead.");
    setBusy(true);
    try {
      const r = await fetch(url);
      if (!r.ok) throw new Error();
      setEnvText(await r.text());
      toast.success(`Loaded ${template?.env_example}`);
    } catch {
      toast.error(`Could not read ${template?.env_example} (private repository, or another name?). Paste it below.`);
    } finally {
      setBusy(false);
    }
  };

  const preview = async () => {
    setBusy(true);
    try {
      const r = await api.post<{ rows: FillRow[] }>("projects/env-preview", { text: envText, domain });
      setRows(r.rows);
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not read the file.");
    } finally {
      setBusy(false);
    }
  };

  const launch = async () => {
    setBusy(true);
    try {
      const body: Record<string, unknown> = {
        project: project ? { id: project.id } : { name: app.name, repo_url: app.repo_url, default_branch: app.branch, template: app.template },
        environment: { name: envName, domain, ci_mode: ciMode, branch: app.branch },
        variables: (rows ?? []).filter((r) => r.value !== null).map((r) => ({ key: r.key, value: r.value, is_secret: r.is_secret, source: r.status === "generated" ? "generated" : r.status === "derived" ? "derived" : "imported" })),
        deploy: true,
      };
      if (where?.mode === "server") body.server = where.serverId;
      if (where?.mode === "cloud") Object.assign(body, { account: where.accountId, new_server: machine });
      if (where?.mode === "custom") body.new_server = custom;
      const r = await api.post<{ project: number; deployment: number | null }>("launch", body);
      toast.success("Launched!", "Follow the deployment live.");
      router.push(r.deployment ? `/deployments/${r.deployment}` : `/projects/${r.project}`);
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Launch failed.");
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto max-w-4xl">
      <div className="mb-8">
        <h1 className="text-2xl font-semibold tracking-tight">Launch a project</h1>
        <p className="mt-1 text-sm text-muted-foreground">Five short steps. Nothing is created until you press Launch.</p>
      </div>

      <ol className="mb-8 flex items-center gap-2">
        {STEPS.map((s, i) => {
          const Icon = s.icon;
          const state = i < step ? "done" : i === step ? "current" : "todo";
          return (
            <li key={s.title} className="flex flex-1 items-center gap-2">
              <span
                className={cn(
                  "grid h-8 w-8 shrink-0 place-items-center rounded-full border text-xs font-semibold transition-colors",
                  state === "done" && "border-primary bg-primary text-primary-foreground",
                  state === "current" && "border-primary bg-primary-soft text-primary",
                  state === "todo" && "border-border text-muted-foreground",
                )}
              >
                {state === "done" ? <Check className="h-4 w-4" /> : <Icon className="h-4 w-4" />}
              </span>
              <span className={cn("hidden text-sm font-medium sm:block", state === "todo" && "text-muted-foreground")}>{s.title}</span>
              {i < STEPS.length - 1 && <span className={cn("h-px flex-1", i < step ? "bg-primary" : "bg-border")} />}
            </li>
          );
        })}
      </ol>

      <Card className="p-6 sm:p-8">
        {step === 0 && (
          <div className="space-y-8 animate-rise">
            <div>
              <h2 className="text-lg font-semibold">Where should it run?</h2>
              <p className="text-sm text-muted-foreground">Pick a cloud and Orbit creates the server, or bring one you already have.</p>
            </div>
            {readyServers.length > 0 && (
              <div>
                <div className="mb-2 text-xs font-medium uppercase tracking-wide text-muted-foreground">Your servers</div>
                <div className="grid gap-3 sm:grid-cols-2">
                  {readyServers.map((s) => (
                    <ChoiceCard key={s.id} selected={where?.mode === "server" && where.serverId === s.id} onClick={() => setWhere({ mode: "server", serverId: s.id })}>
                      <div className="flex items-center gap-3">
                        <ProviderLogo kind={s.provider} size={32} />
                        <div className="min-w-0">
                          <div className="text-sm font-medium">{s.name}</div>
                          <div className="truncate text-xs text-muted-foreground">{s.provider_label} · {s.size || s.ipv4} · {s.environments.length} env.</div>
                        </div>
                      </div>
                    </ChoiceCard>
                  ))}
                </div>
              </div>
            )}
            {(providers.data ?? []).length > 0 && (
              <div>
                <div className="mb-2 text-xs font-medium uppercase tracking-wide text-muted-foreground">A new server on</div>
                <div className="grid gap-3 sm:grid-cols-2">
                  {providers.data!.map((a: CloudAccount) => (
                    <ChoiceCard key={a.id} selected={where?.mode === "cloud" && where.accountId === a.id} onClick={() => { setWhere({ mode: "cloud", accountId: a.id }); setMachine((m) => ({ ...m, region: "", size: "" })); }}>
                      <div className="flex items-center gap-3">
                        <ProviderLogo kind={a.kind} size={32} />
                        <div className="min-w-0">
                          <div className="text-sm font-medium">{a.name}</div>
                          <div className="truncate text-xs text-muted-foreground">{a.account_label || a.kind_label}</div>
                        </div>
                        {a.simulated && <Badge className="ml-auto">simulated</Badge>}
                      </div>
                    </ChoiceCard>
                  ))}
                </div>
              </div>
            )}
            <div>
              <div className="mb-2 text-xs font-medium uppercase tracking-wide text-muted-foreground">Connect</div>
              <div className="grid gap-3 sm:grid-cols-3">
                {PROVIDERS.map((p) => (
                  <ChoiceCard key={p.kind} selected={where?.mode === "connect" && where.kind === p.kind} onClick={() => setWhere({ mode: "connect", kind: p.kind })}>
                    <ProviderLogo kind={p.kind} size={32} />
                    <div className="mt-3 text-sm font-medium">{p.name}</div>
                    <div className="mt-0.5 text-xs text-muted-foreground">{p.tagline}</div>
                    <div className="mt-2 text-xs font-medium text-primary">{p.priceHint}</div>
                  </ChoiceCard>
                ))}
                <ChoiceCard selected={where?.mode === "custom"} onClick={() => setWhere({ mode: "custom" })}>
                  <ProviderLogo kind="custom" size={32} />
                  <div className="mt-3 text-sm font-medium">My own server</div>
                  <div className="mt-0.5 text-xs text-muted-foreground">Any Ubuntu/Debian machine you can SSH into: OVH, Scaleway, a VPS, a box at home.</div>
                  <div className="mt-2 text-xs font-medium text-primary">bring your own</div>
                </ChoiceCard>
              </div>
            </div>
            {where?.mode === "connect" && (
              <div className="rounded-2xl border border-primary/30 bg-primary-soft/40 p-5">
                <ProviderConnect
                  kind={where.kind}
                  onConnected={(a) => {
                    providers.refetch();
                    setWhere({ mode: "cloud", accountId: a.id });
                    toast.success(`${a.kind_label} connected`, a.account_label);
                    setStep(1);
                  }}
                />
              </div>
            )}
          </div>
        )}

        {step === 1 && where?.mode === "cloud" && (
          <div className="space-y-8 animate-rise">
            <div>
              <h2 className="text-lg font-semibold">Your new server on {account?.kind_label}</h2>
              <p className="text-sm text-muted-foreground">Ubuntu 24.04, Docker, a firewall (22/80/443), fail2ban and automatic security updates. Ready in 2–4 minutes.</p>
            </div>
            <Field group label="Region" hint="Close to your users. It cannot be changed later.">
              <RegionPicker regions={regions.data ?? []} value={machine.region} onChange={(region) => setMachine({ ...machine, region, size: "" })} loading={regions.isLoading} />
            </Field>
            <Field group label="Size" hint="You can resize it later in two clicks (a few minutes offline).">
              <SizePicker sizes={sizes.data ?? []} value={machine.size} onChange={(s) => setMachine({ ...machine, size: s })} loading={sizes.isLoading || !machine.region} />
            </Field>
            <Field label="Server name" hint="Lowercase letters, digits and dashes. It becomes the hostname.">
              <Input value={machine.name} onChange={(e) => setMachine({ ...machine, name: e.target.value.toLowerCase().replace(/[^a-z0-9-]/g, "-") })} className="max-w-xs font-mono" />
            </Field>
          </div>
        )}

        {step === 1 && where?.mode === "custom" && (
          <div className="space-y-6 animate-rise">
            <div>
              <h2 className="text-lg font-semibold">Bring your own server</h2>
              <p className="text-sm text-muted-foreground">Ubuntu 22.04+ or Debian 12, with a public IP. Orbit installs everything else.</p>
            </div>
            <div className="rounded-xl border border-border bg-subtle p-5">
              <div className="mb-2 text-sm font-medium">1. Let Orbit in: run this once on the server (as root)</div>
              {sshKey.data && <CodeBlock code={sshKey.data.install_command} title="on your server" />}
              <p className="mt-2 text-xs text-muted-foreground">It adds Orbit’s public key to <span className="font-mono">~/.ssh/authorized_keys</span>. Orbit then turns off password logins for safety.</p>
            </div>
            <div className="grid gap-4 sm:grid-cols-[1fr_8rem_6rem]">
              <Field label="2. Public IPv4 address">
                <Input value={custom.ipv4} onChange={(e) => setCustom({ ...custom, ipv4: e.target.value.trim() })} placeholder="203.0.113.10" className="font-mono" />
              </Field>
              <Field label="SSH user">
                <Input value={custom.ssh_user} onChange={(e) => setCustom({ ...custom, ssh_user: e.target.value })} className="font-mono" />
              </Field>
              <Field label="Port">
                <Input type="number" value={custom.ssh_port} onChange={(e) => setCustom({ ...custom, ssh_port: Number(e.target.value) })} />
              </Field>
            </div>
            <Field label="Name in Orbit">
              <Input value={custom.name} onChange={(e) => setCustom({ ...custom, name: e.target.value.toLowerCase().replace(/[^a-z0-9-]/g, "-") })} className="max-w-xs font-mono" />
            </Field>
          </div>
        )}

        {step === 2 && (
          <div className="space-y-6 animate-rise">
            <div>
              <h2 className="text-lg font-semibold">Your app</h2>
              <p className="text-sm text-muted-foreground">A Git repository with a Docker Compose file. Orbit clones it on the server and runs it.</p>
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              {(templates.data ?? []).map((t) => (
                <ChoiceCard key={t.id} selected={app.template === t.id} onClick={() => setApp({ ...app, template: t.id })} disabled={Boolean(project)}>
                  <div className="flex items-start gap-3">
                    <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-muted text-lg">{TEMPLATE_ICONS[t.id] ?? "📦"}</span>
                    <div>
                      <div className="flex items-center gap-2 text-sm font-medium">{t.label}</div>
                      <div className="mt-0.5 text-xs text-muted-foreground">{t.description}</div>
                      <div className="mt-1.5 font-mono text-[11px] text-muted-foreground">{t.compose_files.join(" + ")}</div>
                    </div>
                  </div>
                </ChoiceCard>
              ))}
            </div>
            <div className="grid gap-4 sm:grid-cols-[1fr_10rem]">
              <Field label="Repository URL" hint="Public: https://github.com/owner/repo · Private: git@github.com:owner/repo.git">
                <Input value={app.repo_url} onChange={(e) => setApp({ ...app, repo_url: e.target.value.trim() })} placeholder="https://github.com/you/your-app" className="font-mono" disabled={Boolean(project)} />
              </Field>
              <Field label="Branch">
                <Input value={app.branch} onChange={(e) => setApp({ ...app, branch: e.target.value.trim() })} className="font-mono" disabled={Boolean(project)} />
              </Field>
            </div>
            <Field label="Project name">
              <Input value={app.name} onChange={(e) => setApp({ ...app, name: e.target.value })} placeholder="My app" disabled={Boolean(project)} />
            </Field>
            {project && (
              <div className="space-y-3 rounded-xl border border-primary/30 bg-primary-soft/40 p-5">
                <div className="text-sm font-medium">Give Orbit read access to the repository</div>
                <ol className="list-decimal space-y-1 pl-5 text-sm text-muted-foreground">
                  <li>On GitHub: your repository → Settings → Deploy keys → Add deploy key.</li>
                  <li>Title “Orbit”, paste the key below, leave “Allow write access” unticked.</li>
                </ol>
                <CopyField value={project.deploy_key_public} />
                <div className="flex items-center gap-3">
                  <Button variant="outline" size="sm" onClick={checkRepo} loading={busy}>Check access</Button>
                  {repoCheck && <span className={cn("text-sm", repoCheck.ok ? "text-success" : "text-danger")}>{repoCheck.message}</span>}
                </div>
              </div>
            )}
          </div>
        )}

        {step === 3 && (
          <div className="space-y-6 animate-rise">
            <div>
              <h2 className="text-lg font-semibold">Settings & secrets</h2>
              <p className="text-sm text-muted-foreground">Give Orbit your example env file: it generates every secret, fills in your domain, and asks only for what it cannot know.</p>
            </div>
            <div className="grid gap-4 sm:grid-cols-[1fr_12rem]">
              <Field label="Domain" hint="Create an A record pointing to the server's IP (shown after launch). HTTPS is automatic." optional>
                <div className="relative">
                  <Globe className="absolute top-2.5 left-3 h-4 w-4 text-muted-foreground" />
                  <Input value={domain} onChange={(e) => { setDomain(e.target.value.trim().toLowerCase().replace(/^https?:\/\//, "")); setRows(null); }} placeholder="www.example.com" className="pl-9 font-mono" />
                </div>
              </Field>
              <Field label="Environment">
                <Input value={envName} onChange={(e) => setEnvName(e.target.value)} />
              </Field>
            </div>
            <Field label="When should Orbit deploy?">
              <Select value={ciMode} onChange={(e) => setCiMode(e.target.value as typeof ciMode)}>
                <option value="orbit">On every push to {app.branch} (Orbit builds, tests and deploys)</option>
                <option value="external">After my GitHub Actions tests pass (Orbit gives you the workflow)</option>
                <option value="manual">Only when I click Deploy</option>
              </Select>
            </Field>
            <div className="space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-sm font-medium">Example env file <span className="font-mono text-xs text-muted-foreground">({template?.env_example})</span></span>
                {rawUrl(app.repo_url, app.branch, "x") && (
                  <Button variant="outline" size="sm" onClick={fetchExample} loading={busy}>
                    <CloudDownload className="h-4 w-4" /> Load from GitHub
                  </Button>
                )}
              </div>
              <Textarea
                value={envText}
                onChange={(e) => { setEnvText(e.target.value); setRows(null); }}
                placeholder={"# Paste .env.production.example here\nAPI_SECRET_KEY=REPLACE_generate\nPOSTGRES_PASSWORD=REPLACE_generate\nDATABASE_URL=postgres://app:REPLACE_same_as_POSTGRES_PASSWORD@postgres:5432/app"}
                className="min-h-40 font-mono text-xs"
                spellCheck={false}
              />
              <div className="flex items-center gap-3">
                <Button onClick={preview} loading={busy} disabled={!envText.trim()}>
                  <Wand2 className="h-4 w-4" /> Fill it for me
                </Button>
                <span className="text-xs text-muted-foreground">No file? Skip: you can add variables later.</span>
              </div>
            </div>
            {rows && <EnvFillTable rows={rows} onChange={(key, value) => setRows(rows.map((r) => (r.key === key ? { ...r, value } : r)))} />}
            {rows && missing.length > 0 && (
              <Callout tone="warning" title={`${missing.length} value${missing.length > 1 ? "s" : ""} still needed`}>
                You can launch now: the deployment checks will wait for them, and you can fill them in the project’s Variables tab.
              </Callout>
            )}
          </div>
        )}

        {step === 4 && (
          <div className="space-y-6 animate-rise">
            <div>
              <h2 className="text-lg font-semibold">Ready for launch</h2>
              <p className="text-sm text-muted-foreground">Here is exactly what Orbit will do.</p>
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <Card className="p-4">
                <div className="text-xs text-muted-foreground">Server</div>
                <div className="mt-1 text-sm font-medium">
                  {where?.mode === "server" && servers.data?.find((s) => s.id === where.serverId)?.name}
                  {where?.mode === "cloud" && `${machine.name} · ${account?.kind_label} ${machine.region} · ${machine.size}`}
                  {where?.mode === "custom" && `${custom.name} · ${custom.ssh_user}@${custom.ipv4}`}
                </div>
                {where?.mode === "cloud" && size && <div className="mt-1 text-xs text-muted-foreground">{size.vcpus} vCPU · {size.memory_gb} GB · {money(size.price_monthly)}</div>}
              </Card>
              <Card className="p-4">
                <div className="text-xs text-muted-foreground">App</div>
                <div className="mt-1 text-sm font-medium">{app.name} · {template?.label}</div>
                <div className="mt-1 truncate font-mono text-xs text-muted-foreground">{app.repo_url || "demo repository"} @ {app.branch}</div>
              </Card>
              <Card className="p-4">
                <div className="text-xs text-muted-foreground">Address</div>
                <div className="mt-1 text-sm font-medium">{domain ? `https://${domain}` : "The server's IP (no domain yet)"}</div>
              </Card>
              <Card className="p-4">
                <div className="text-xs text-muted-foreground">Variables</div>
                <div className="mt-1 text-sm font-medium">{rows ? `${rows.length} variables, ${rows.filter((r) => r.status === "generated").length} generated secrets` : "None yet"}</div>
              </Card>
            </div>
            <ol className="space-y-3 rounded-xl border border-border bg-subtle p-5 text-sm">
              {[
                where?.mode === "cloud" ? "Create the machine and install Docker, the firewall and security updates (2–4 min)" : where?.mode === "custom" ? "Connect over SSH and install Docker, the firewall and security updates" : "Use the server you picked",
                "Clone your repository and write the .env (readable by root only)",
                "Build the images, start the stack, and check it answers",
                "Schedule nightly backups of the database and files (03:15 UTC)",
                ciMode === "orbit" ? `Redeploy automatically on every push to ${app.branch} (once you add the webhook)` : ciMode === "external" ? "Give you a GitHub Actions workflow that deploys after the tests" : "Wait for you to click Deploy next time",
              ].map((line, i) => (
                <li key={i} className="flex gap-3">
                  <span className="grid h-5 w-5 shrink-0 place-items-center rounded-full bg-primary text-[11px] font-semibold text-primary-foreground">{i + 1}</span>
                  {line}
                </li>
              ))}
            </ol>
          </div>
        )}

        <div className="mt-8 flex items-center justify-between border-t border-border pt-6">
          <Button variant="ghost" onClick={back} disabled={step === 0 || busy}>
            <ArrowLeft className="h-4 w-4" /> Back
          </Button>
          {step < STEPS.length - 1 ? (
            <Button onClick={next} disabled={!canNext} loading={busy}>
              {step === 2 && sshRepo && !project ? "Create & get the deploy key" : "Continue"} <ArrowRight className="h-4 w-4" />
            </Button>
          ) : (
            <Button size="lg" onClick={launch} loading={busy}>
              <Rocket className="h-4 w-4" /> Launch
            </Button>
          )}
        </div>
      </Card>
    </div>
  );
}
