"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { AuthFrame } from "@/components/layout/auth-frame";
import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/feedback";
import { Field, Input } from "@/components/ui/form";
import { RequestError, session } from "@/lib/api/browser";

const schema = z
  .object({
    name: z.string().min(1, "Your name"),
    email: z.string().email("A valid e-mail address"),
    password: z.string().min(12, "At least 12 characters"),
    confirm: z.string(),
  })
  .refine((v) => v.password === v.confirm, { message: "The two passwords differ", path: ["confirm"] });

type Values = z.infer<typeof schema>;

export default function SetupPage() {
  const router = useRouter();
  const [error, setError] = useState("");
  const { register, handleSubmit, formState, setError: setFieldError } = useForm<Values>({ resolver: zodResolver(schema) });

  const submit = handleSubmit(async (values) => {
    setError("");
    try {
      await session("setup", { name: values.name, email: values.email, password: values.password });
      router.replace("/");
      router.refresh();
    } catch (err) {
      if (err instanceof RequestError && err.fields?.password) setFieldError("password", { message: err.fields.password[0] });
      else setError(err instanceof Error ? err.message : "Setup failed.");
    }
  });

  return (
    <AuthFrame title="Welcome to Orbit" subtitle="Create the owner account of this installation. It takes ten seconds.">
      <form onSubmit={submit} className="space-y-4">
        {error && <Callout tone="error">{error}</Callout>}
        <Field label="Your name" error={formState.errors.name?.message}>
          <Input autoFocus {...register("name")} placeholder="Ada Lovelace" />
        </Field>
        <Field label="E-mail" error={formState.errors.email?.message}>
          <Input type="email" autoComplete="username" {...register("email")} placeholder="you@company.com" />
        </Field>
        <Field label="Password" error={formState.errors.password?.message} hint="12 characters or more. A passphrase is perfect.">
          <Input type="password" autoComplete="new-password" {...register("password")} />
        </Field>
        <Field label="Confirm password" error={formState.errors.confirm?.message}>
          <Input type="password" autoComplete="new-password" {...register("confirm")} />
        </Field>
        <Button type="submit" size="lg" className="w-full" loading={formState.isSubmitting}>
          Create my account
        </Button>
      </form>
    </AuthFrame>
  );
}
