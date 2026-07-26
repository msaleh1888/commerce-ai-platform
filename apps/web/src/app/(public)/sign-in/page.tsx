import { Suspense } from "react";

import { SignInForm } from "@/features/auth/components/SignInForm";

export default function SignInPage() {
  return (
    <main className="flex min-h-screen items-center justify-center bg-surface-application px-4 py-10">
      <section className="w-full max-w-sm border border-border bg-surface-raised p-6 shadow-raised" aria-labelledby="sign-in-title">
        <p className="text-sm font-semibold text-accent-deep">Commerce AI</p>
        <h1 className="mt-2 text-2xl font-semibold text-text-primary" id="sign-in-title">Sign in</h1>
        <p className="mb-6 mt-2 text-sm text-text-muted">Open your tenant-scoped catalog operations workspace.</p>
        <Suspense fallback={<p className="text-sm text-text-muted">Loading sign in.</p>}>
          <SignInForm />
        </Suspense>
      </section>
    </main>
  );
}
