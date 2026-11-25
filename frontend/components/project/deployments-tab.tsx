"use client";

import { Rocket } from "lucide-react";
import { DeploymentRow } from "@/components/domain/lists";
import { Card } from "@/components/ui/card";
import { EmptyState, Skeleton } from "@/components/ui/feedback";
import type { Environment } from "@/lib/api/types";
import { useDeployments } from "@/lib/hooks";

export function DeploymentsTab({ env }: { env: Environment }) {
  const deployments = useDeployments({ environment: env.id, limit: 100 });
  if (deployments.isLoading) return <Skeleton className="h-64" />;
  if (!deployments.data?.length) {
    return <EmptyState icon={<Rocket className="h-5 w-5" />} title="No deployment yet">Press Deploy at the top right, or push to {env.branch}.</EmptyState>;
  }
  return (
    <Card>
      <div className="divide-y divide-border">{deployments.data.map((d) => <DeploymentRow key={d.id} d={d} showProject={false} />)}</div>
    </Card>
  );
}
