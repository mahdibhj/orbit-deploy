// Shapes of the backend's answers (apps/*/serializers.py). Kept by hand, next to the hooks that use them.

export type Role = "viewer" | "developer" | "admin" | "owner";

export type User = {
  id: number;
  email: string;
  name: string;
  display_name: string;
  role: Role;
  is_active: boolean;
  totp_enabled: boolean;
  date_joined: string;
  last_seen_at: string | null;
};

export type ProviderKind = "hetzner" | "digitalocean" | "aws" | "ovh" | "demo";

export type CloudAccount = {
  id: number;
  name: string;
  kind: ProviderKind;
  kind_label: string;
  default_region: string;
  created_at: string;
  verified_at: string | null;
  account_label: string;
  server_count: number;
  simulated: boolean;
};

export type Region = { id: string; name: string; city: string; country: string };

export type Size = {
  id: string;
  name: string;
  vcpus: number;
  memory_gb: number;
  disk_gb: number;
  price_monthly: number;
  price_hourly: number;
  arch: string;
  regions: string[] | null;
  note: string;
  tier: "" | "starter" | "recommended" | "performance";
};

export type FirewallRule = { port: string; protocol: "tcp" | "udp"; source: string; label?: string };

export type ServerStatus = "provisioning" | "bootstrapping" | "ready" | "resizing" | "rebooting" | "unreachable" | "error" | "deleting" | "deleted";

export type Server = {
  id: number;
  name: string;
  provider: ProviderKind | "custom";
  provider_label: string;
  account: number | null;
  account_name: string | null;
  provider_id: string;
  region: string;
  size: string;
  vcpus: number;
  memory_gb: number;
  disk_gb: number;
  price_monthly: string;
  ipv4: string | null;
  ipv6: string;
  ssh_user: string;
  ssh_port: number;
  status: ServerStatus;
  status_label: string;
  status_message: string;
  error: string;
  os_name: string;
  docker_version: string;
  firewall: FirewallRule[];
  created_at: string;
  ready_at: string | null;
  last_seen_at: string | null;
  simulated: boolean;
  managed: boolean;
  environments: { id: number; name: string; project_id: number; project: string }[];
  latest: { cpu: number; memory: number; disk: number; t: string } | null;
};

export type MetricPoint = {
  t: string;
  cpu: number;
  memory: number;
  disk: number;
  load: number;
  memory_used: number;
  memory_total: number;
  disk_used: number;
  disk_total: number;
};

export type Container = {
  name: string;
  project: string;
  service: string;
  state: string;
  status: string;
  image: string;
  cpu: number;
  mem: number;
  mem_usage: string;
};

export type Service = {
  name: string;
  image: string;
  replicas: number;
  scalable: boolean;
  stateful: boolean;
  reason: string;
  built?: boolean;
  cpu_per_copy?: number | null;
};

export type DeploymentStatus = "waiting" | "queued" | "running" | "succeeded" | "failed" | "rolled_back" | "cancelled";

export type DeploymentSummary = {
  id: number;
  number: number;
  status: DeploymentStatus;
  commit_sha: string;
  commit_message: string;
  created_at: string;
  finished_at: string | null;
  trigger: string;
};

export type EnvironmentStatus = "new" | "waiting" | "deploying" | "live" | "failed" | "stopped";

export type Environment = {
  id: number;
  project: number;
  project_name: string;
  project_slug: string;
  name: string;
  slug: string;
  kind: "production" | "staging" | "preview";
  server: number | null;
  server_name: string | null;
  server_ip: string | null;
  server_status: ServerStatus | null;
  server_simulated: boolean;
  branch: string;
  domain: string;
  url: string;
  path: string;
  ci_mode: "orbit" | "external" | "manual";
  health_path: string;
  pre_deploy_backup: boolean;
  test_command: string;
  rollback_on_failure: boolean;
  compose_project_name: string;
  services: Service[];
  status: EnvironmentStatus;
  status_label: string;
  current: DeploymentSummary | null;
  last: DeploymentSummary | null;
  dns_ok: boolean | null;
  dns_checked_at: string | null;
  created_at: string;
  variable_count: number;
};

export type Project = {
  id: number;
  name: string;
  slug: string;
  description: string;
  template: string;
  template_label: string;
  color: string;
  repo_url: string;
  default_branch: string;
  compose_files: string[];
  deploy_key_public: string;
  uses_ssh_git: boolean;
  created_at: string;
  environments: Environment[];
};

export type Template = {
  id: string;
  label: string;
  description: string;
  compose_files: string[];
  health_path: string;
  env_example: string;
  icon: string;
};

export type Variable = {
  key: string;
  value: string | null;
  preview: string;
  is_secret: boolean;
  source: "manual" | "generated" | "derived" | "imported";
  updated_at: string;
};

export type FillRow = {
  key: string;
  value: string | null;
  status: "generated" | "derived" | "kept" | "needs_input" | "existing" | "updated";
  hint: string;
  is_secret: boolean;
};

export type Check = { ok: boolean; level: "ok" | "warning" | "error"; title: string; detail: string };

export type Step = {
  key: string;
  name: string;
  position: number;
  status: "pending" | "running" | "succeeded" | "failed" | "skipped";
  started_at: string | null;
  finished_at: string | null;
};

export type Deployment = {
  id: number;
  number: number;
  environment: number;
  environment_name: string;
  project_id: number;
  project_name: string;
  status: DeploymentStatus;
  status_label: string;
  trigger: string;
  trigger_label: string;
  branch: string;
  commit_sha: string;
  commit_message: string;
  commit_author: string;
  previous_sha: string;
  created_by_name: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  duration: number | null;
  error: string;
  steps?: Step[];
  domain?: string;
  server_name?: string | null;
  repo_url?: string;
  is_current?: boolean;
  rollback_of?: number | null;
  promoted_from?: { id: number; number: number; environment: number; environment_name: string } | null;
};

export type PromotionPlan = {
  source: { id: number; name: string; kind: Environment["kind"]; branch: string; domain: string };
  target: { id: number; name: string; kind: Environment["kind"]; branch: string; domain: string };
  version: DeploymentSummary & { branch: string; commit_author: string };
  live: DeploymentSummary | null;
  same_version: boolean;
  compare_url: string;
  backup_first: boolean;
  rollback_on_failure: boolean;
  tests: boolean;
  reference: { version: string; rows: number } | null;
  missing_variables: string[];
  warnings: { code: string; title: string; detail: string }[];
};

export type PromotionPreview = {
  sources: { id: number; name: string; kind: Environment["kind"]; commit_sha: string }[];
  plan: PromotionPlan | null;
};

export type LogLine = { seq: number; step: string; text: string; level: "out" | "info" | "error" | "success" };

export type ActivityEvent = {
  id: number;
  verb: string;
  level: "info" | "success" | "warning" | "error";
  message: string;
  target_type: string;
  target_id: string;
  project_id: number | null;
  metadata: Record<string, unknown> & { link?: string };
  actor: string | null;
  created_at: string;
};

export type StorageTarget = {
  id: number;
  name: string;
  provider: string;
  provider_label: string;
  endpoint_url: string;
  region: string;
  bucket: string;
  prefix: string;
  created_at: string;
  verified_at: string | null;
  in_use: number;
};

export type BackupPolicy = {
  id: number;
  environment: number;
  enabled: boolean;
  schedule: string;
  retention_days: number;
  keep_local: number;
  target: number | null;
  target_name: string | null;
  include_database: boolean;
  db_service: string;
  db_user_var: string;
  db_name_var: string;
  volume_paths: string[];
  next_run_at: string | null;
  last_run_at: string | null;
};

export type BackupFile = { kind: "database" | "volumes"; name: string; size: number; sha256: string; remote_key: string; local: boolean };

export type Backup = {
  id: number;
  environment: number;
  environment_name: string;
  status: "running" | "succeeded" | "failed";
  trigger: string;
  trigger_label: string;
  started_at: string;
  finished_at: string | null;
  size_bytes: number;
  files: BackupFile[];
  offsite: boolean;
  error: string;
  created_by_name: string | null;
};

export type AutoscaleRule = {
  id: number;
  environment: number;
  service: string;
  metric: "cpu" | "memory";
  scale_up_above: number;
  scale_down_below: number;
  min_replicas: number;
  max_replicas: number;
  sustained_minutes: number;
  cooldown_minutes: number;
  enabled: boolean;
  last_action_at: string | null;
};

export type ScalingEvent = {
  id: number;
  kind: "replicas" | "recommendation";
  service: string;
  from_replicas: number;
  to_replicas: number;
  reason: string;
  automatic: boolean;
  status: string;
  error: string;
  actor_name: string | null;
  created_at: string;
};

export type ScalingView = {
  services: Service[];
  rules: AutoscaleRule[];
  events: ScalingEvent[];
  server: { id: number | null; name: string | null; size: string | null; vcpus: number; memory_gb: number; managed: boolean; cpu: number | null; memory: number | null };
  max_replicas: number;
};

export type Overview = {
  counts: {
    projects: number;
    environments: number;
    live: number;
    servers: number;
    servers_ready: number;
    deployments_week: number;
    success_rate: number | null;
    backups_week: number;
    failed_backups_week: number;
  };
  monthly_cost: number;
  getting_started: Record<"provider" | "server" | "project" | "deployed" | "backups" | "team", boolean>;
  warnings: { level: "error" | "warning"; title: string; detail?: string; link?: string }[];
  environments: Environment[];
  recent_deployments: Deployment[];
  activity: ActivityEvent[];
};

export type NotificationChannel = {
  id: number;
  name: string;
  kind: "slack" | "discord" | "webhook";
  url_hint: string;
  events: string[];
  enabled: boolean;
  created_at: string;
  last_error: string;
};

export type Invite = { id: number; email: string; role: Role; created_by: string; created_at: string; expires_at: string; accepted_at: string | null; token?: string };

export type CI = { webhook_url: string; webhook_secret: string; deploy_hook_url: string; deploy_key: string; uses_ssh_git: boolean; workflow: string };

export type ReferenceRelease = { id: number; version: string; rows: number; files: number; size_bytes: number; note: string; source: string; created_at: string };

export type ReferenceSync = {
  id: number;
  environment: number;
  environment_name: string;
  release: number;
  version: string;
  trigger: "push" | "deploy" | "manual";
  trigger_label: string;
  status: "queued" | "running" | "succeeded" | "failed" | "waiting";
  result: { created?: number; updated?: number; unchanged?: number; files_written?: number; files_kept?: number };
  error: string;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  log?: string;
};

export type ReferenceOverview = {
  supported: boolean;
  orbit_url: string;
  storage: { id: number; name: string; bucket: string } | null;
  storage_choice: number | null;
  token: string | null;
  releases: ReferenceRelease[];
  environments: {
    id: number; name: string; slug: string; auto: boolean; applied_version: string | null; applied_at: string | null;
    up_to_date: boolean; deployed: boolean; last_sync: ReferenceSync | null;
  }[];
  syncs: ReferenceSync[];
};
