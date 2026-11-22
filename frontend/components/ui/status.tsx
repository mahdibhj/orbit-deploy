import type { ReactNode } from "react";
import { cn } from "./cn";

type Tone = "neutral" | "success" | "warning" | "danger" | "info" | "primary";

const badgeTones: Record<Tone, string> = {
  neutral: "bg-muted text-muted-foreground border-border",
  success: "bg-success-soft text-success border-success/20",
  warning: "bg-warning-soft text-warning border-warning/25",
  danger: "bg-danger-soft text-danger border-danger/25",
  info: "bg-info-soft text-info border-info/20",
  primary: "bg-primary-soft text-primary border-primary/20",
};

export function Badge({ tone = "neutral", children, className, dot }: { tone?: Tone; children: ReactNode; className?: string; dot?: boolean | "pulse" }) {
  return (
    <span className={cn("inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-xs font-medium whitespace-nowrap", badgeTones[tone], className)}>
      {dot && <span className={cn("h-1.5 w-1.5 rounded-full bg-current", dot === "pulse" && "pulse-dot")} />}
      {children}
    </span>
  );
}

const STATUS: Record<string, { tone: Tone; label: string; pulse?: boolean }> = {
  // deployments
  waiting: { tone: "neutral", label: "Waiting for server", pulse: true },
  queued: { tone: "neutral", label: "Queued", pulse: true },
  running: { tone: "info", label: "Deploying", pulse: true },
  succeeded: { tone: "success", label: "Live" },
  failed: { tone: "danger", label: "Failed" },
  rolled_back: { tone: "warning", label: "Rolled back" },
  cancelled: { tone: "neutral", label: "Cancelled" },
  // environments
  new: { tone: "neutral", label: "Not deployed" },
  deploying: { tone: "info", label: "Deploying", pulse: true },
  live: { tone: "success", label: "Live" },
  stopped: { tone: "neutral", label: "Stopped" },
  // servers
  provisioning: { tone: "info", label: "Creating", pulse: true },
  bootstrapping: { tone: "info", label: "Installing Docker", pulse: true },
  ready: { tone: "success", label: "Ready" },
  resizing: { tone: "warning", label: "Resizing", pulse: true },
  rebooting: { tone: "warning", label: "Rebooting", pulse: true },
  unreachable: { tone: "danger", label: "Unreachable" },
  error: { tone: "danger", label: "Error" },
  deleting: { tone: "neutral", label: "Deleting", pulse: true },
  // steps
  pending: { tone: "neutral", label: "Pending" },
  skipped: { tone: "neutral", label: "Skipped" },
};

export function StatusBadge({ status, label }: { status: string; label?: string }) {
  const s = STATUS[status] ?? { tone: "neutral" as Tone, label: status };
  return (
    <Badge tone={s.tone} dot={s.pulse ? "pulse" : true}>
      {label ?? s.label}
    </Badge>
  );
}

export function StatusDot({ status, className }: { status: string; className?: string }) {
  const s = STATUS[status] ?? { tone: "neutral" as Tone };
  const color = { neutral: "text-muted-foreground", success: "text-success", warning: "text-warning", danger: "text-danger", info: "text-info", primary: "text-primary" }[s.tone];
  return <span className={cn("inline-block h-2 w-2 shrink-0 rounded-full bg-current", color, s.pulse && "pulse-dot", className)} />;
}

export function isActive(status: string) {
  return Boolean(STATUS[status]?.pulse);
}
