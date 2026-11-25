"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/feedback";
import { Select } from "@/components/ui/form";
import { Segmented } from "@/components/ui/tabs";
import { api } from "@/lib/api/browser";
import type { Environment } from "@/lib/api/types";

export function LogsTab({ env }: { env: Environment }) {
  const [service, setService] = useState(env.services.find((s) => s.name === "backend")?.name ?? env.services[0]?.name ?? "");
  const [tail, setTail] = useState("200");
  const [follow, setFollow] = useState(false);
  const logs = useQuery({
    queryKey: ["logs", env.id, service, tail],
    queryFn: () => api.get<{ lines: string[] }>(`environments/${env.id}/logs`, { service, tail }),
    enabled: Boolean(env.current && service),
    refetchInterval: follow ? 4000 : false,
  });

  if (!env.current) return <Callout tone="info">Logs appear once the environment is deployed.</Callout>;
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <Select value={service} onChange={(e) => setService(e.target.value)} className="w-48">
          {env.services.map((s) => <option key={s.name} value={s.name}>{s.name}</option>)}
        </Select>
        <Segmented value={tail} onChange={setTail} options={[{ value: "100", label: "100" }, { value: "200", label: "200" }, { value: "1000", label: "1000" }]} />
        <Button variant={follow ? "primary" : "outline"} size="sm" onClick={() => setFollow(!follow)}>{follow ? "Following" : "Follow"}</Button>
        <Button variant="ghost" size="sm" onClick={() => logs.refetch()} loading={logs.isFetching}><RefreshCw className="h-3.5 w-3.5" /> Refresh</Button>
      </div>
      {logs.error && <Callout tone="error">{logs.error.message}</Callout>}
      <div className="terminal h-[32rem] overflow-auto rounded-xl border border-white/10 p-4 font-mono text-[12px] leading-relaxed">
        {(logs.data?.lines ?? []).map((line, i) => (
          <div key={i} className={/error|exception|traceback|fatal/i.test(line) ? "text-red-400" : /warn/i.test(line) ? "text-amber-300" : ""}>{line}</div>
        ))}
        {logs.isLoading && <div className="text-white/40">Loading…</div>}
        {logs.data?.lines.length === 0 && <div className="text-white/40">No output.</div>}
      </div>
    </div>
  );
}
