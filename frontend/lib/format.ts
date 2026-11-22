const rtf = new Intl.RelativeTimeFormat("en", { numeric: "auto" });

export function timeAgo(iso: string | null | undefined): string {
  if (!iso) return "never";
  const seconds = Math.round((new Date(iso).getTime() - Date.now()) / 1000);
  const abs = Math.abs(seconds);
  if (abs < 45) return seconds <= 0 ? "just now" : "in a few seconds";
  if (abs < 3600) return rtf.format(Math.round(seconds / 60), "minute");
  if (abs < 86400) return rtf.format(Math.round(seconds / 3600), "hour");
  if (abs < 86400 * 30) return rtf.format(Math.round(seconds / 86400), "day");
  return new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

export function dateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
}

export function duration(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined) return "—";
  if (seconds < 60) return `${Math.round(seconds)}s`;
  const m = Math.floor(seconds / 60);
  const s = Math.round(seconds % 60);
  return m < 60 ? `${m}m ${s.toString().padStart(2, "0")}s` : `${Math.floor(m / 60)}h ${m % 60}m`;
}

export function bytes(n: number | null | undefined): string {
  if (!n) return "0 B";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let i = 0;
  let value = n;
  while (value >= 1024 && i < units.length - 1) {
    value /= 1024;
    i += 1;
  }
  return `${value.toFixed(value < 10 && i > 0 ? 1 : 0)} ${units[i]}`;
}

export function money(value: number | string | null | undefined, suffix = "/mo"): string {
  const n = Number(value ?? 0);
  if (n === 0) return "Free";
  // Providers bill in their own currency (OVHcloud Canada in CAD; AWS, DigitalOcean and OVHcloud US in USD; Hetzner and OVHcloud Europe in EUR): Orbit shows the number as given.
  return `${n.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}${suffix}`;
}

export function shortSha(sha: string | null | undefined): string {
  return sha ? sha.slice(0, 7) : "—";
}

export function plural(n: number, word: string, many?: string) {
  return `${n} ${n === 1 ? word : (many ?? `${word}s`)}`;
}

/** "every day at 03:15 UTC" from the cron expressions the backup screen offers. */
export function describeCron(expr: string): string {
  const presets: Record<string, string> = {
    "15 3 * * *": "Every day at 03:15 UTC",
    "0 */6 * * *": "Every 6 hours",
    "0 * * * *": "Every hour",
    "0 3 * * 0": "Every Sunday at 03:00 UTC",
    "30 2 * * *": "Every day at 02:30 UTC",
  };
  return presets[expr] ?? `Cron: ${expr} (UTC)`;
}
