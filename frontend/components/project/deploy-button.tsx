"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { ChevronDown, Rocket } from "lucide-react";
import { api, RequestError } from "@/lib/api/browser";
import type { Deployment, Environment } from "@/lib/api/types";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Callout } from "@/components/ui/feedback";
import { Field, Input } from "@/components/ui/form";
import { toast } from "@/lib/toast";
import { useQueryClient } from "@tanstack/react-query";

export function DeployButton({ env }: { env: Environment }) {
  const router = useRouter();
  const client = useQueryClient();
  const [open, setOpen] = useState(false);
  const [sha, setSha] = useState("");
  const [loading, setLoading] = useState(false);
  const [blocked, setBlocked] = useState<string | null>(null);

  const deploy = async (force = false) => {
    setLoading(true);
    try {
      const d = await api.post<Deployment>(`environments/${env.id}/deploy`, { sha: sha.trim(), force });
      client.invalidateQueries({ queryKey: ["project"] });
      toast.success(`Deployment #${d.number} started`);
      router.push(`/deployments/${d.id}`);
    } catch (e) {
      if (e instanceof RequestError && e.code === "preflight_failed") setBlocked(e.message);
      else toast.error(e instanceof Error ? e.message : "Could not deploy.");
    } finally {
      setLoading(false);
    }
  };

  const busy = env.status === "deploying" || env.status === "waiting";
  return (
    <>
      <div className="inline-flex">
        <Button onClick={() => deploy()} loading={loading} disabled={busy} className="rounded-r-none">
          <Rocket className="h-4 w-4" /> {busy ? "Deploying…" : "Deploy"}
        </Button>
        <Button onClick={() => setOpen(true)} className="rounded-l-none border-l border-white/20 px-2" disabled={busy} aria-label="Deploy options">
          <ChevronDown className="h-4 w-4" />
        </Button>
      </div>
      <Dialog
        open={open}
        onClose={() => setOpen(false)}
        title="Deploy a specific version"
        description={`By default Orbit deploys the latest commit of ${env.branch}.`}
        footer={<Button onClick={() => { setOpen(false); deploy(); }} loading={loading}><Rocket className="h-4 w-4" /> Deploy</Button>}
      >
        <Field label="Commit SHA" hint="Leave empty for the latest commit of the branch." optional>
          <Input value={sha} onChange={(e) => setSha(e.target.value)} placeholder="a1b2c3d…" className="font-mono" />
        </Field>
      </Dialog>
      <Dialog
        open={blocked !== null}
        onClose={() => setBlocked(null)}
        title="Not ready to deploy yet"
        footer={
          <>
            <Button variant="ghost" onClick={() => setBlocked(null)}>OK, I’ll fix it</Button>
            <Button variant="danger-soft" onClick={() => { setBlocked(null); deploy(true); }}>Deploy anyway</Button>
          </>
        }
      >
        <Callout tone="warning"><span className="whitespace-pre-line">{blocked}</span></Callout>
        <p className="mt-3 text-sm text-muted-foreground">The Overview tab lists every check. Deploying anyway usually ends in a failed deployment (your live version stays up).</p>
      </Dialog>
    </>
  );
}
