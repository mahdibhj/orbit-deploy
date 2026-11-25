"use client";

import { useState } from "react";
import { ExternalLink, ShieldCheck } from "lucide-react";
import { api } from "@/lib/api/browser";
import type { CloudAccount, ProviderKind } from "@/lib/api/types";
import { providerGuide } from "@/lib/guides";
import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/feedback";
import { Field, Input, Select } from "@/components/ui/form";

export function ProviderLogo({
  kind,
  size = 36,
}: {
  kind: string;
  size?: number;
}) {
  const guide = providerGuide(kind);
  const letter =
    {
      hetzner: "H",
      digitalocean: "DO",
      aws: "aws",
      ovh: "OVH",
      demo: "◎",
      custom: ">_",
    }[kind] ?? "?";
  const color = guide?.color ?? "#64748b";
  return (
    <span
      className="grid shrink-0 place-items-center rounded-xl font-bold text-white"
      style={{
        width: size,
        height: size,
        background: color,
        fontSize: letter.length > 2 ? size * 0.3 : size * 0.38,
      }}
    >
      {letter}
    </span>
  );
}

/** Connects one cloud account: the guide on the left of the form says exactly where the token is. */
export function ProviderConnect({
  kind,
  onConnected,
}: {
  kind: ProviderKind;
  onConnected: (account: CloudAccount) => void;
}) {
  const guide = providerGuide(kind)!;
  const [name, setName] = useState(
    guide.kind === "demo" ? "Demo cloud" : guide.name,
  );
  const [values, setValues] = useState<Record<string, string>>(() =>
    Object.fromEntries(
      guide.fields
        .filter((f) => f.options)
        .map((f) => [f.key, f.options![0].value]),
    ),
  );
  const [error, setError] = useState("");
  const link = guide.linkFor ? guide.linkFor(values) : guide.link;
  const [loading, setLoading] = useState(false);

  const connect = async () => {
    setLoading(true);
    setError("");
    try {
      const account = await api.post<CloudAccount>("providers", {
        name,
        kind,
        credentials: values,
      });
      onConnected(account);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not connect.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="grid gap-6 md:grid-cols-2">
      <div className="rounded-xl border border-border bg-subtle p-5">
        <div className="mb-3 flex items-center gap-3">
          <ProviderLogo kind={kind} size={32} />
          <div>
            <div className="text-sm font-semibold">{guide.name}</div>
            <div className="text-xs text-muted-foreground">
              {guide.priceHint}
            </div>
          </div>
        </div>
        <ol className="space-y-2.5 text-sm">
          {guide.steps.map((s, i) => (
            <li key={i} className="flex gap-3">
              <span className="grid h-5 w-5 shrink-0 place-items-center rounded-full bg-primary-soft text-[11px] font-semibold text-primary">
                {i + 1}
              </span>
              <span className="text-muted-foreground">{s}</span>
            </li>
          ))}
        </ol>
        {link && (
          <a
            href={link.href}
            target="_blank"
            rel="noreferrer"
            className="mt-4 inline-flex items-center gap-1.5 text-sm font-medium text-primary hover:underline"
          >
            {link.label} <ExternalLink className="h-3.5 w-3.5" />
          </a>
        )}
      </div>
      <div className="space-y-4">
        <Field
          label="Name in Orbit"
          hint="Useful if you connect several projects or accounts."
        >
          <Input value={name} onChange={(e) => setName(e.target.value)} />
        </Field>
        {guide.fields.map((f) => (
          <Field key={f.key} label={f.label} hint={f.hint}>
            {f.options ? (
              <Select
                value={values[f.key] ?? ""}
                onChange={(e) =>
                  setValues({ ...values, [f.key]: e.target.value })
                }
              >
                {f.options.map((o) => (
                  <option key={o.value} value={o.value}>
                    {o.label}
                  </option>
                ))}
              </Select>
            ) : (
              <Input
                type={f.secret ? "password" : "text"}
                autoComplete="off"
                spellCheck={false}
                placeholder={f.placeholder}
                value={values[f.key] ?? ""}
                onChange={(e) =>
                  setValues({ ...values, [f.key]: e.target.value })
                }
                className="font-mono"
              />
            )}
          </Field>
        ))}
        {error && <Callout tone="error">{error}</Callout>}
        <div className="flex items-center gap-3">
          <Button
            onClick={connect}
            loading={loading}
            disabled={guide.fields.some((f) => !values[f.key]?.trim())}
          >
            {kind === "demo" ? "Use the demo cloud" : "Verify & connect"}
          </Button>
          {kind !== "demo" && (
            <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
              <ShieldCheck className="h-3.5 w-3.5 text-success" /> Encrypted at
              rest, never shown again.
            </span>
          )}
        </div>
      </div>
    </div>
  );
}
