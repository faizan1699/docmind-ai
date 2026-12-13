"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { AuthShell } from "@/components/auth-shell";
import { Button, Input, Label, Spinner } from "@/components/ui";
import { ApiError } from "@/lib/api";
import { register } from "@/lib/auth";
import { useAuthStore } from "@/store/auth";

export default function RegisterPage() {
  const router = useRouter();
  const status = useAuthStore((state) => state.status);
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (status === "authenticated") router.replace("/dashboard");
  }, [router, status]);

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    setError(null);
    if (password !== confirm) {
      setError("Passwords do not match.");
      return;
    }
    setLoading(true);
    try {
      const session = await register(name, email, password);
      useAuthStore.getState().setAuthenticated(session.user);
      router.replace("/dashboard");
    } catch (cause) {
      setError(
        cause instanceof ApiError ? cause.message : "Account creation failed. Please try again.",
      );
    } finally {
      setLoading(false);
    }
  };

  if (status === "loading") {
    return (
      <div className="flex min-h-screen items-center justify-center">
        <Spinner />
      </div>
    );
  }

  return (
    <AuthShell
      footer={
        <span>
          Already have an account?{" "}
          <Link className="font-medium text-brand-300 hover:text-brand-200" href="/login">
            Sign in
          </Link>
        </span>
      }
      subtitle="Create a private workspace for your documents."
      title="Create your account"
    >
      <form className="space-y-4" onSubmit={submit}>
        <div>
          <Label htmlFor="name">Full name</Label>
          <Input
            autoComplete="name"
            id="name"
            onChange={(event) => setName(event.target.value)}
            placeholder="Ada Lovelace"
            required
            value={name}
          />
        </div>
        <div>
          <Label htmlFor="email">Work email</Label>
          <Input
            autoComplete="email"
            id="email"
            onChange={(event) => setEmail(event.target.value)}
            placeholder="you@company.com"
            required
            type="email"
            value={email}
          />
        </div>
        <div>
          <Label htmlFor="password">Password</Label>
          <Input
            autoComplete="new-password"
            id="password"
            minLength={8}
            onChange={(event) => setPassword(event.target.value)}
            placeholder="At least 8 characters, one digit"
            required
            type="password"
            value={password}
          />
        </div>
        <div>
          <Label htmlFor="confirm">Confirm password</Label>
          <Input
            autoComplete="new-password"
            id="confirm"
            onChange={(event) => setConfirm(event.target.value)}
            placeholder="Repeat password"
            required
            type="password"
            value={confirm}
          />
        </div>
        {error ? (
          <p className="rounded-xl border border-rose-400/20 bg-rose-500/10 px-3 py-2 text-xs text-rose-200">
            {error}
          </p>
        ) : null}
        <Button className="w-full" loading={loading} size="lg" type="submit">
          Create workspace
        </Button>
        <p className="text-center text-[11px] leading-relaxed text-slate-500">
          By continuing you agree to keep your account credentials private. Document content is
          never used outside your workspace.
        </p>
      </form>
    </AuthShell>
  );
}
