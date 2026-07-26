"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";

import { AppShell, type ShellDemoContext } from "@/components/layout";
import { getSession, logout } from "@/features/auth/api";
import type { DemoSessionView } from "@/features/demo-data/contracts";
import { CurrentSessionProvider } from "@/lib/auth";

type ShellSessionState =
  | { readonly kind: "loading" }
  | { readonly kind: "authenticated"; readonly session: DemoSessionView }
  | { readonly kind: "signed_out" };

type AuthenticatedShellBoundaryProps = {
  children: ReactNode;
  demoContext: ShellDemoContext;
};

export function AuthenticatedShellBoundary({ children, demoContext }: AuthenticatedShellBoundaryProps) {
  const [sessionState, setSessionState] = useState<ShellSessionState>({ kind: "loading" });
  const router = useRouter();

  useEffect(() => {
    let cancelled = false;

    getSession()
      .then((session) => {
        if (!cancelled) {
          setSessionState({ kind: "authenticated", session });
        }
      })
      .catch(() => {
        if (cancelled) {
          return;
        }

        setSessionState({ kind: "signed_out" });
      });

    return () => {
      cancelled = true;
    };
  }, [demoContext.session]);

  useEffect(() => {
    if (sessionState.kind === "signed_out") {
      const returnTo = `${window.location.pathname}${window.location.search}`;
      router.replace(`/sign-in?returnTo=${encodeURIComponent(returnTo)}`);
    }
  }, [router, sessionState.kind]);

  if (sessionState.kind === "loading") {
    return <ShellStatus title="Restoring session" detail="Checking the secure Commerce AI session." />;
  }

  if (sessionState.kind === "signed_out") {
    return <ShellStatus title="Authentication required" detail="Opening sign in." />;
  }

  async function signOut() {
    await logout();
    router.replace("/sign-in");
    router.refresh();
  }

  return (
    <CurrentSessionProvider session={sessionState.session} sessionMode={sessionState.kind}>
      <AppShell
        processingIndicator={demoContext.processingIndicator}
        session={sessionState.session}
        sessionMode={sessionState.kind}
        onSignOut={signOut}
      >
        {children}
      </AppShell>
    </CurrentSessionProvider>
  );
}

function ShellStatus({ detail, title }: { detail: string; title: string }) {
  return (
    <main className="flex min-h-screen items-center justify-center bg-surface-application px-6" id="main-workspace">
      <div aria-live="polite" className="w-full max-w-md border border-border bg-surface-raised p-6 shadow-raised">
        <p className="text-sm font-semibold text-text-primary">{title}</p>
        <p className="mt-2 text-sm text-text-muted">{detail}</p>
      </div>
    </main>
  );
}
