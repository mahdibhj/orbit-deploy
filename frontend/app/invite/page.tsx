"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { AuthFrame } from "@/components/layout/auth-frame";
import { Button } from "@/components/ui/button";
import { Callout, Spinner } from "@/components/ui/feedback";
import { Field, Input } from "@/components/ui/form";
import { session } from "@/lib/api/browser";

function InviteForm() {
  const router = useRouter();
  const token = useSearchParams().get("token") ?? "";
  const [invite, setInvite] = useState<{ email: string; role: string } | null>(null);
  const [error, setError] = useState("");
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    fetch(`/api/bff/auth/invite?token=${encodeURIComponent(token)}`)
      .then(async (r) => {
        const data = await r.json();
        if (!r.ok) throw new Error(data.detail);
        setInvite(data);
      })
      .catch((e) => setError(e.message || "This invitation is not valid."));
  }, [token]);

  if (error && !invite) return <Callout tone="error">{error}</Callout>;
  if (!invite) return <div className="grid place-items-center py-6"><Spinner /></div>;

  return (
    <form
      className="space-y-4"
      onSubmit={async (e) => {
        e.preventDefault();
        setLoading(true);
        setError("");
        try {
          await session("invite", { token, name, password });
          router.replace("/");
          router.refresh();
        } catch (err) {
          setError(err instanceof Error ? err.message : "Could not join.");
        } finally {
          setLoading(false);
        }
      }}
    >
      <Callout tone="info">
        You are joining as <b className="capitalize text-foreground">{invite.role}</b> with <b className="text-foreground">{invite.email}</b>.
      </Callout>
      {error && <Callout tone="error">{error}</Callout>}
      <Field label="Your name">
        <Input autoFocus required value={name} onChange={(e) => setName(e.target.value)} />
      </Field>
      <Field label="Choose a password" hint="12 characters or more.">
        <Input type="password" autoComplete="new-password" required minLength={12} value={password} onChange={(e) => setPassword(e.target.value)} />
      </Field>
      <Button type="submit" size="lg" className="w-full" loading={loading}>
        Join the team
      </Button>
    </form>
  );
}

export default function InvitePage() {
  return (
    <AuthFrame title="You're invited to Orbit">
      <Suspense>
        <InviteForm />
      </Suspense>
    </AuthFrame>
  );
}
