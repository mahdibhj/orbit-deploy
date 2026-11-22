"use client";

import { useMutation, useQuery, useQueryClient, type QueryKey } from "@tanstack/react-query";
import { api } from "./api/browser";
import type {
  ReferenceOverview,
  ReferenceSync,
  ActivityEvent,
  AutoscaleRule,
  Backup,
  BackupPolicy,
  CI,
  Check,
  CloudAccount,
  Deployment,
  Environment,
  Invite,
  NotificationChannel,
  Overview,
  Project,
  Region,
  ScalingView,
  Server,
  Size,
  StorageTarget,
  Template,
  User,
  Variable,
} from "./api/types";
import { errorMessage, toast } from "./toast";

const ACTIVE_DEPLOY = ["waiting", "queued", "running"];
const BUSY_SERVER = ["provisioning", "bootstrapping", "resizing", "rebooting", "deleting"];

export const useMe = () => useQuery({ queryKey: ["me"], queryFn: () => api.get<User>("auth/me") });
export const useOverview = () => useQuery({ queryKey: ["overview"], queryFn: () => api.get<Overview>("overview"), refetchInterval: 15_000 });

export const useProviders = () => useQuery({ queryKey: ["providers"], queryFn: () => api.get<CloudAccount[]>("providers") });
export const useRegions = (account?: number | null) =>
  useQuery({ queryKey: ["regions", account], queryFn: () => api.get<Region[]>(`providers/${account}/regions`), enabled: Boolean(account), staleTime: 3_600_000 });
export const useSizes = (account?: number | null, region?: string) =>
  useQuery({
    queryKey: ["sizes", account, region],
    queryFn: () => api.get<Size[]>(`providers/${account}/sizes`, { region }),
    enabled: Boolean(account && region),
    staleTime: 3_600_000,
  });

export const useServers = () =>
  useQuery({
    queryKey: ["servers"],
    queryFn: () => api.get<Server[]>("servers"),
    refetchInterval: (q) => ((q.state.data ?? []).some((s) => BUSY_SERVER.includes(s.status)) ? 3000 : 20_000),
  });
export const useServer = (id: number) =>
  useQuery({
    queryKey: ["server", id],
    queryFn: () => api.get<Server>(`servers/${id}`),
    refetchInterval: (q) => (q.state.data && BUSY_SERVER.includes(q.state.data.status) ? 2500 : 15_000),
  });

export const useTemplates = () => useQuery({ queryKey: ["templates"], queryFn: () => api.get<Template[]>("projects/templates"), staleTime: Infinity });
export const useProjects = () => useQuery({ queryKey: ["projects"], queryFn: () => api.get<Project[]>("projects"), refetchInterval: 15_000 });
export const useProject = (id: number) =>
  useQuery({
    queryKey: ["project", id],
    queryFn: () => api.get<Project>(`projects/${id}`),
    refetchInterval: (q) => ((q.state.data?.environments ?? []).some((e) => ["deploying", "waiting"].includes(e.status)) ? 3000 : 15_000),
  });
export const useEnvironments = () => useQuery({ queryKey: ["environments"], queryFn: () => api.get<Environment[]>("environments") });
export const useVariables = (env?: number) =>
  useQuery({ queryKey: ["variables", env], queryFn: () => api.get<Variable[]>(`environments/${env}/variables`), enabled: Boolean(env) });
export const usePreflight = (env?: number) =>
  useQuery({ queryKey: ["preflight", env], queryFn: () => api.get<Check[]>(`environments/${env}/preflight`), enabled: Boolean(env) });
export const useCI = (project: number) => useQuery({ queryKey: ["ci", project], queryFn: () => api.get<CI>(`projects/${project}/ci`) });

export const useDeployments = (query: { environment?: number; project?: number; limit?: number } = {}) =>
  useQuery({
    queryKey: ["deployments", query],
    queryFn: () => api.get<Deployment[]>("deployments", query),
    refetchInterval: (q) => ((q.state.data ?? []).some((d) => ACTIVE_DEPLOY.includes(d.status)) ? 2500 : 15_000),
  });
export const useDeployment = (id: number) =>
  useQuery({
    queryKey: ["deployment", id],
    queryFn: () => api.get<Deployment>(`deployments/${id}`),
    refetchInterval: (q) => (q.state.data && ACTIVE_DEPLOY.includes(q.state.data.status) ? 2000 : false),
  });

export const useStorage = () =>
  useQuery({ queryKey: ["storage"], queryFn: () => api.get<{ targets: StorageTarget[]; providers: Record<string, { label: string; endpoint: string }> }>("storage") });
export const usePolicy = (env?: number) =>
  useQuery({ queryKey: ["policy", env], queryFn: () => api.get<BackupPolicy>(`environments/${env}/backup-policy`), enabled: Boolean(env) });
export const useBackups = (query: { environment?: number; project?: number } = {}) =>
  useQuery({
    queryKey: ["backups", query],
    queryFn: () => api.get<Backup[]>("backups", query),
    refetchInterval: (q) => ((q.state.data ?? []).some((b) => b.status === "running") ? 2500 : 20_000),
  });
export const useReference = (project?: number) =>
  useQuery({
    queryKey: ["reference", project],
    queryFn: () => api.get<ReferenceOverview>(`projects/${project}/reference`),
    enabled: Boolean(project),
    refetchInterval: (q) => ((q.state.data?.syncs ?? []).some((s) => s.status === "queued" || s.status === "running") ? 3000 : 30_000),
  });
export const useReferenceSync = (id?: number) =>
  useQuery({
    queryKey: ["reference-sync", id],
    queryFn: () => api.get<ReferenceSync>(`reference-syncs/${id}`),
    enabled: Boolean(id),
    refetchInterval: (q) => (q.state.data && ["queued", "running"].includes(q.state.data.status) ? 2000 : false),
  });
export const useScaling = (env?: number) =>
  useQuery({ queryKey: ["scaling", env], queryFn: () => api.get<ScalingView>(`environments/${env}/scaling`), enabled: Boolean(env), refetchInterval: 10_000 });
export const useRules = (env?: number) =>
  useQuery({ queryKey: ["rules", env], queryFn: () => api.get<AutoscaleRule[]>("scaling/rules", { environment: env }), enabled: Boolean(env) });

export const useActivity = (query: Record<string, string | number | undefined> = {}) =>
  useQuery({ queryKey: ["activity", query], queryFn: () => api.get<ActivityEvent[]>("activity", query), refetchInterval: 15_000 });
export const useMembers = () => useQuery({ queryKey: ["members"], queryFn: () => api.get<User[]>("team/members") });
export const useInvites = (enabled = true) => useQuery({ queryKey: ["invites"], queryFn: () => api.get<Invite[]>("team/invites"), enabled });
export const useChannels = () =>
  useQuery({ queryKey: ["channels"], queryFn: () => api.get<{ channels: NotificationChannel[]; events: Record<string, string> }>("notifications/channels") });
export const useSSHKey = () =>
  useQuery({ queryKey: ["ssh-key"], queryFn: () => api.get<{ public_key: string; fingerprint: string; install_command: string }>("ssh-key"), staleTime: Infinity });

/** A mutation that toasts its outcome and refreshes the screens it affects. */
export function useAction<TVars = void, TResult = unknown>(
  fn: (vars: TVars) => Promise<TResult>,
  { success, invalidate = [], onSuccess }: { success?: string | ((r: TResult) => string); invalidate?: QueryKey[]; onSuccess?: (r: TResult, v: TVars) => void } = {},
) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: (result, vars) => {
      if (success) toast.success(typeof success === "function" ? success(result) : success);
      for (const key of invalidate) client.invalidateQueries({ queryKey: key });
      onSuccess?.(result, vars);
    },
    onError: (error) => toast.error(errorMessage(error)),
  });
}
