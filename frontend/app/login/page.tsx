"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { KeyRound } from "lucide-react";
import { AuthFrame } from "@/components/layout/auth-frame";
import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/feedback";
import { Field, Input } from "@/components/ui/form";
import { RequestError, session } from "@/lib/api/browser";

function LoginForm() {
  const router = useRouter();
  const params = useSearchParams();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [needsCode, setNeedsCode] = useState(false);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  // A brand-new installation has no account yet: the first screen is the owner's setup, not a sign-in.
  useEffect(() => {
    fetch("/api/bff/auth/status")
      .then((r) => r.json())
      .then((s) => s?.needs_setup && router.replace("/setup"))
      .catch(() => undefined);
  }, [router]);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError("");
    try {
      await session("login", { email, password, code: needsCode ? code : undefined });
      const next = params.get("next");
      router.replace(next && next.startsWith("/") && !next.startsWith("//") ? next : "/");
      router.refresh();
    } catch (err) {
      if (err instanceof RequestError && err.code === "mfa_required") {
        setNeedsCode(true);
      } else {
        setError(err instanceof Error ? err.message : "Could not sign in.");
      }
    } finally {
      setLoading(false);
    }
  };

  return (
    <form onSubmit={submit} className="space-y-4">
      {error && <Callout tone="error">{error}</Callout>}
      {!needsCode ? (
        <>
          <Field label="E-mail">
            <Input type="email" autoComplete="username" autoFocus required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@company.com" />
          </Field>
          <Field label="Password">
            <Input type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
          </Field>
        </>
      ) : (
        <Field label="Authenticator code" hint="The 6-digit code from your authenticator app.">
          <div className="relative">
            <KeyRound className="absolute top-2.5 left-3 h-4 w-4 text-muted-foreground" />
            <Input
              inputMode="numeric"
              autoComplete="one-time-code"
              autoFocus
              maxLength={7}
              value={code}
              onChange={(e) => setCode(e.target.value)}
              className="pl-9 font-mono tracking-[0.3em]"
              placeholder="000000"
            />
          </div>
        </Field>
      )}
      <Button type="submit" size="lg" className="w-full" loading={loading}>
        {needsCode ? "Verify" : "Sign in"}
      </Button>
    </form>
  );
}

export default function LoginPage() {
  return (
    <AuthFrame title="Sign in to Orbit" subtitle="Your deployments, backups and servers in one place." footer="New teammate? Use the invitation link you were given.">
      <Suspense>
        <LoginForm />
      </Suspense>
    </AuthFrame>
  );
}
