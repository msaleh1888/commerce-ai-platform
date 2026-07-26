"use client";

import { LogIn } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { useState, type FormEvent } from "react";

import { Button } from "@/components/ui";
import { AuthApiError, login } from "@/features/auth/api";

export function safeReturnPath(value: string | null): string {
  if (!value || !value.startsWith("/") || value.startsWith("//")) return "/dashboard";
  return value;
}
export function SignInForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const [submitting, setSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting) return;
    const formData = new FormData(event.currentTarget);
    const email = String(formData.get("email") ?? "");
    const password = String(formData.get("password") ?? "");
    setSubmitting(true);
    setErrorMessage(null);
    try {
      await login(email, password);
      router.replace(safeReturnPath(searchParams.get("returnTo")));
      router.refresh();
    } catch (error) {
      setErrorMessage(
        error instanceof AuthApiError && error.status === 401
          ? "The email or password is incorrect."
          : "Sign in is unavailable. Check the API connection and try again.",
      );
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="space-y-4" onSubmit={submit}>
      <label className="block text-sm font-medium text-text-secondary">
        Email
        <input
          autoComplete="username"
          className="mt-1 min-h-10 w-full rounded-md border border-border bg-surface-raised px-3 text-text-primary"
          defaultValue="nora.manager@northstar.example"
          name="email"
          required
          type="email"
        />
      </label>
      <label className="block text-sm font-medium text-text-secondary">
        Password
        <input
          autoComplete="current-password"
          className="mt-1 min-h-10 w-full rounded-md border border-border bg-surface-raised px-3 text-text-primary"
          name="password"
          required
          type="password"
        />
      </label>
      {errorMessage && <p aria-live="polite" className="text-sm text-status-failed">{errorMessage}</p>}
      <Button className="w-full" disabled={submitting} icon={<LogIn aria-hidden="true" size={16} />} type="submit" variant="primary">
        {submitting ? "Signing in" : "Sign in"}
      </Button>
    </form>
  );
}
