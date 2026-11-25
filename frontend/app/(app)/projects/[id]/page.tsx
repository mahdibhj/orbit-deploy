"use client";

import { useParams, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { ArrowUpRight, BookCopy, DatabaseBackup, FileCode2, FolderGit2, GitBranch, Layers, LayoutGrid, Plus, Rocket, ScrollText, Settings2, Workflow } from "lucide-react";
import { BackupsTab } from "@/components/project/backups-tab";
import { CITab } from "@/components/project/ci-tab";
import { DeploymentsTab } from "@/components/project/deployments-tab";
import { EnvOverview } from "@/components/project/env-overview";
import { LogsTab } from "@/components/project/logs-tab";
import { ReferenceTab } from "@/components/project/reference-tab";
import { NewEnvironmentDialog } from "@/components/project/new-environment";
import { ScalingTab } from "@/components/project/scaling-tab";
import { SettingsTab } from "@/components/project/settings-tab";
import { VariablesTab } from "@/components/project/variables-tab";
import { DeployButton } from "@/components/project/deploy-button";
import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/ui/card";
import { EmptyState, PageLoader } from "@/components/ui/feedback";
import { Badge, StatusBadge } from "@/components/ui/status";
import { Segmented, Tabs } from "@/components/ui/tabs";
import { useProject } from "@/lib/hooks";
import { TEMPLATE_ICONS } from "@/lib/guides";

const TABS = [
  { id: "overview", label: "Overview", icon: <LayoutGrid className="h-4 w-4" /> },
  { id: "deployments", label: "Deployments", icon: <Rocket className="h-4 w-4" /> },
  { id: "variables", label: "Variables", icon: <FileCode2 className="h-4 w-4" /> },
  { id: "ci", label: "CI/CD", icon: <Workflow className="h-4 w-4" /> },
  { id: "backups", label: "Backups", icon: <DatabaseBackup className="h-4 w-4" /> },
  { id: "reference", label: "Reference data", icon: <BookCopy className="h-4 w-4" /> },
  { id: "scaling", label: "Scaling", icon: <Layers className="h-4 w-4" /> },
  { id: "logs", label: "Logs", icon: <ScrollText className="h-4 w-4" /> },
  { id: "settings", label: "Settings", icon: <Settings2 className="h-4 w-4" /> },
];

function ProjectView() {
  const { id } = useParams<{ id: string }>();
  const search = useSearchParams();
  const router = useRouter();
  const project = useProject(Number(id));
  const [envId, setEnvId] = useState<number | null>(search.get("env") ? Number(search.get("env")) : null);
  const [tab, setTab] = useState(search.get("tab") ?? "overview");
  const [adding, setAdding] = useState(false);

  useEffect(() => {
    const envs = project.data?.environments ?? [];
    if (envs.length && !envs.some((e) => e.id === envId)) setEnvId(envs[0].id);
  }, [project.data, envId]);
  useEffect(() => {
    const params = new URLSearchParams();
    if (envId) params.set("env", String(envId));
    if (tab !== "overview") params.set("tab", tab);
    router.replace(`/projects/${id}${params.size ? `?${params}` : ""}`, { scroll: false });
  }, [envId, tab, id, router]);

  if (project.isLoading || !project.data) return <PageLoader />;
  const p = project.data;
  const env = p.environments.find((e) => e.id === envId) ?? p.environments[0];
  const repoHref = p.repo_url.startsWith("git@") ? `https://${p.repo_url.slice(4).replace(":", "/").replace(/\.git$/, "")}` : p.repo_url;

  return (
    <>
      <PageHeader
        eyebrow={<span className="flex items-center gap-2">{TEMPLATE_ICONS[p.template]} {p.template_label}</span>}
        title={p.name}
        description={
          p.repo_url ? (
            <a href={repoHref} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1.5 font-mono text-xs hover:text-foreground">
              <FolderGit2 className="h-3.5 w-3.5" /> {p.repo_url} <ArrowUpRight className="h-3 w-3" />
            </a>
          ) : (
            "No repository"
          )
        }
        actions={env && <DeployButton env={env} />}
      />

      {p.environments.length === 0 ? (
        <EmptyState icon={<Rocket className="h-5 w-5" />} title="No environment yet" action={<Button onClick={() => setAdding(true)}><Plus className="h-4 w-4" /> Add an environment</Button>}>
          An environment is one running copy of this project (production, staging) on one server.
        </EmptyState>
      ) : (
        <>
          <div className="mb-4 flex flex-wrap items-center gap-3">
            {p.environments.length > 1 ? (
              <Segmented
                value={String(env.id)}
                onChange={(v) => setEnvId(Number(v))}
                options={p.environments.map((e) => ({ value: String(e.id), label: <span className="flex items-center gap-1.5">{e.name}</span> }))}
              />
            ) : (
              <Badge tone="primary">{env.name}</Badge>
            )}
            <StatusBadge status={env.status} />
            <span className="flex items-center gap-1 text-xs text-muted-foreground"><GitBranch className="h-3.5 w-3.5" /> {env.branch}</span>
            {env.server_simulated && <Badge>demo server</Badge>}
            <Button variant="ghost" size="sm" className="ml-auto" onClick={() => setAdding(true)}>
              <Plus className="h-4 w-4" /> Environment
            </Button>
          </div>
          <Tabs items={TABS} value={tab} onChange={setTab} className="mb-6" />
          <div key={`${env.id}-${tab}`} className="animate-rise">
            {tab === "overview" && <EnvOverview env={env} environments={p.environments} onTab={setTab} />}
            {tab === "deployments" && <DeploymentsTab env={env} />}
            {tab === "variables" && <VariablesTab env={env} />}
            {tab === "ci" && <CITab project={p} env={env} />}
            {tab === "backups" && <BackupsTab env={env} />}
            {tab === "reference" && <ReferenceTab project={p} env={env} />}
            {tab === "scaling" && <ScalingTab env={env} />}
            {tab === "logs" && <LogsTab env={env} />}
            {tab === "settings" && <SettingsTab project={p} env={env} />}
          </div>
        </>
      )}
      <NewEnvironmentDialog project={p} open={adding} onClose={() => setAdding(false)} onCreated={(e) => { setEnvId(e); setTab("variables"); }} />
    </>
  );
}

export default function ProjectPage() {
  return (
    <Suspense fallback={<PageLoader />}>
      <ProjectView />
    </Suspense>
  );
}
