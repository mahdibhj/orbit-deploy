"use client";

import { useState } from "react";
import { Rocket } from "lucide-react";
import { DeploymentRow } from "@/components/domain/lists";
import { ButtonLink } from "@/components/ui/button";
import { Card, PageHeader } from "@/components/ui/card";
import { EmptyState, PageLoader } from "@/components/ui/feedback";
import { Select } from "@/components/ui/form";
import { useDeployments, useProjects } from "@/lib/hooks";

export default function DeploymentsPage() {
  const [project, setProject] = useState<number | undefined>();
  const projects = useProjects();
  const deployments = useDeployments({ project, limit: 100 });
  return (
    <>
      <PageHeader
        title="Deployments"
        description="Every release of every environment, with its full log."
        actions={
          <Select value={project ?? ""} onChange={(e) => setProject(e.target.value ? Number(e.target.value) : undefined)} className="w-56">
            <option value="">All projects</option>
            {(projects.data ?? []).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </Select>
        }
      />
      {deployments.isLoading ? (
        <PageLoader />
      ) : (deployments.data ?? []).length === 0 ? (
        <EmptyState icon={<Rocket className="h-5 w-5" />} title="No deployment yet" action={<ButtonLink href="/new">Launch a project</ButtonLink>} />
      ) : (
        <Card>
          <div className="divide-y divide-border">{deployments.data!.map((d) => <DeploymentRow key={d.id} d={d} />)}</div>
        </Card>
      )}
    </>
  );
}
