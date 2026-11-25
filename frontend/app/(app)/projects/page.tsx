"use client";

import Link from "next/link";
import { FolderGit2, GitBranch, Plus } from "lucide-react";
import { ButtonLink } from "@/components/ui/button";
import { Card, PageHeader } from "@/components/ui/card";
import { EmptyState, PageLoader } from "@/components/ui/feedback";
import { StatusDot } from "@/components/ui/status";
import { useProjects } from "@/lib/hooks";
import { TEMPLATE_ICONS } from "@/lib/guides";
import { timeAgo } from "@/lib/format";

export default function ProjectsPage() {
  const projects = useProjects();
  if (projects.isLoading) return <PageLoader />;
  const list = projects.data ?? [];
  return (
    <>
      <PageHeader
        title="Projects"
        description="Each project is one repository. Each environment is one running copy of it."
        actions={<ButtonLink href="/new"><Plus className="h-4 w-4" /> New project</ButtonLink>}
      />
      {list.length === 0 ? (
        <EmptyState icon={<FolderGit2 className="h-5 w-5" />} title="No project yet" action={<ButtonLink href="/new">Launch your first project</ButtonLink>}>
          Point Orbit at a Git repository with a Docker Compose file. It does the rest.
        </EmptyState>
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {list.map((p) => (
            <Link key={p.id} href={`/projects/${p.id}`}>
              <Card className="h-full p-5 transition-all hover:border-input hover:shadow-pop">
                <div className="flex items-start gap-3">
                  <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-muted text-xl">{TEMPLATE_ICONS[p.template] ?? "📦"}</span>
                  <div className="min-w-0 flex-1">
                    <div className="truncate font-semibold">{p.name}</div>
                    <div className="truncate font-mono text-xs text-muted-foreground">{p.repo_url || "no repository"}</div>
                  </div>
                  <span className="text-xs text-muted-foreground">{p.template_label}</span>
                </div>
                <div className="mt-4 space-y-2">
                  {p.environments.length === 0 && <div className="text-sm text-muted-foreground">No environment yet.</div>}
                  {p.environments.map((e) => (
                    <div key={e.id} className="flex items-center gap-3 rounded-lg bg-subtle px-3 py-2 text-sm">
                      <StatusDot status={e.status} />
                      <span className="font-medium">{e.name}</span>
                      <span className="flex items-center gap-1 text-xs text-muted-foreground"><GitBranch className="h-3 w-3" />{e.branch}</span>
                      <span className="ml-auto truncate text-xs text-muted-foreground">{e.domain || e.server_name || "—"}</span>
                      <span className="hidden text-xs text-muted-foreground sm:inline">{e.current ? timeAgo(e.current.finished_at) : e.status_label}</span>
                    </div>
                  ))}
                </div>
              </Card>
            </Link>
          ))}
        </div>
      )}
    </>
  );
}
