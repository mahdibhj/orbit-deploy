"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { ActivityList } from "@/components/domain/lists";
import { Card, PageHeader } from "@/components/ui/card";
import { PageLoader } from "@/components/ui/feedback";
import { Segmented } from "@/components/ui/tabs";
import { useActivity } from "@/lib/hooks";
import { useLive } from "@/lib/live";

export default function ActivityPage() {
  const [level, setLevel] = useState<"" | "error" | "warning" | "success">("");
  const activity = useActivity({ level: level || undefined, limit: 200 });
  const client = useQueryClient();
  useLive("/ws/activity/", () => client.invalidateQueries({ queryKey: ["activity"] }));
  return (
    <>
      <PageHeader
        title="Activity"
        description="Everything people and Orbit did: deployments, backups, scaling, sign-ins, secrets revealed."
        actions={<Segmented value={level} onChange={setLevel} options={[{ value: "", label: "All" }, { value: "error", label: "Errors" }, { value: "warning", label: "Warnings" }, { value: "success", label: "Successes" }]} />}
      />
      {activity.isLoading ? <PageLoader /> : <Card className="py-2"><ActivityList events={activity.data ?? []} /></Card>}
    </>
  );
}
