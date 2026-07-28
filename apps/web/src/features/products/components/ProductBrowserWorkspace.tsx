"use client";

import { RefreshCw } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { Button, Panel } from "@/components/ui";
import { ApiClientError } from "@/lib/api-client";
import { useCurrentSession } from "@/lib/auth";

import { browseProducts } from "../api";
import {
  beginProductBrowserRequest,
  failProductBrowserRequest,
  productErrorToIntent,
  productsIdleState,
  toProductBrowserReadyState,
  type ProductBrowserState,
} from "../state/product-browser-state";
import { ProductTable } from "./ProductTable";

function productListErrorMessage(error: unknown): string {
  const intent = productErrorToIntent(error);
  if (intent.kind === "show_permission_denied") return "You do not have permission to browse supplier products.";
  if (intent.kind === "show_error") return intent.message;
  return "Supplier products could not be loaded.";
}

export function ProductBrowserWorkspace() {
  const { session } = useCurrentSession();
  const router = useRouter();
  const searchParams = useSearchParams();
  const urlCursor = searchParams.get("cursor");
  const urlLimit = Number(searchParams.get("limit"));
  const pageLimit = Number.isInteger(urlLimit) && urlLimit >= 1 && urlLimit <= 100 ? urlLimit : 50;
  const [state, setState] = useState<ProductBrowserState>(() =>
    productsIdleState(session.allowedCapabilities, session.activeTenant.id),
  );
  const [cursorStack, setCursorStack] = useState<(string | null)[]>([]);
  const requestGeneration = useRef(0);
  const activeRequest = useRef<AbortController | null>(null);
  const canBrowse = session.allowedCapabilities.includes("catalog.product:read");

  useEffect(() => {
    activeRequest.current?.abort();
    requestGeneration.current += 1;
    setCursorStack([]);
    setState(productsIdleState(session.allowedCapabilities, session.activeTenant.id, state));
    if (canBrowse) void runPage(urlCursor, { kind: "replace" });
  }, [session.activeTenant.id, session.allowedCapabilities, pageLimit]);

  async function runPage(
    cursor: string | null,
    stackMode: { readonly kind: "replace" } | { readonly kind: "push"; readonly previousCursor: string | null } | { readonly kind: "pop" } = { kind: "replace" },
  ) {
    if (!canBrowse) return;
    const generation = requestGeneration.current + 1;
    requestGeneration.current = generation;
    activeRequest.current?.abort();
    const controller = new AbortController();
    activeRequest.current = controller;
    setState((current) => beginProductBrowserRequest(current, cursor));
    try {
      const response = await browseProducts({ cursor, limit: pageLimit, signal: controller.signal });
      if (requestGeneration.current !== generation) return;
      setState(toProductBrowserReadyState(response, session.activeTenant.id, cursor));
      setCursorStack((current) => {
        if (stackMode.kind === "push") return [...current, stackMode.previousCursor];
        if (stackMode.kind === "pop") return current.slice(0, -1);
        return current;
      });
      const params = new URLSearchParams();
      if (cursor) params.set("cursor", cursor);
      if (pageLimit !== 50) params.set("limit", String(pageLimit));
      router.replace(params.toString() ? `/products?${params.toString()}` : "/products");
    } catch (error) {
      if (error instanceof ApiClientError && error.kind === "aborted") return;
      if (productErrorToIntent(error).kind === "redirect_to_sign_in") {
        setState({ kind: "initial_loading", tenantId: session.activeTenant.id });
        router.replace("/sign-in?returnTo=%2Fproducts");
        return;
      }
      if (productErrorToIntent(error).kind === "show_permission_denied") {
        setState({
          kind: "permission_denied",
          tenantId: session.activeTenant.id,
          message: "catalog.product:read is required to browse supplier products.",
        });
        return;
      }
      if (requestGeneration.current === generation) {
        setState((current) => failProductBrowserRequest(current, productListErrorMessage(error)));
      }
    } finally {
      if (requestGeneration.current === generation) activeRequest.current = null;
    }
  }

  const previousCursor = cursorStack.length > 0 ? cursorStack[cursorStack.length - 1] : null;
  return (
    <div className="mx-auto flex w-full max-w-7xl flex-col gap-4">
      <ProductBrowserStateView
        onFirstPage={() => runPage(null, { kind: "replace" })}
        onNextPage={
          (state.kind === "ready" || state.kind === "empty") && state.nextCursor
            ? () => runPage(state.nextCursor, { kind: "push", previousCursor: state.currentCursor })
            : undefined
        }
        onPreviousPage={
          (state.kind === "ready" || state.kind === "empty") && cursorStack.length > 0
            ? () => runPage(previousCursor, { kind: "pop" })
            : undefined
        }
        onRetry={(state.kind === "ready" || state.kind === "empty") && state.refresh === "failed" ? () => runPage(state.requestedCursor) : undefined}
        state={state}
      />
    </div>
  );
}

export function ProductBrowserStateView({
  onFirstPage,
  onNextPage,
  onPreviousPage,
  onRetry,
  state,
}: {
  readonly onFirstPage?: () => void;
  readonly onNextPage?: () => void;
  readonly onPreviousPage?: () => void;
  readonly onRetry?: () => void;
  readonly state: ProductBrowserState;
}) {
  if (state.kind === "permission_denied") {
    return <Panel title="Supplier products"><p className="text-sm text-text-muted">{state.message}</p></Panel>;
  }
  if (state.kind === "initial_loading") {
    return <Panel title="Supplier products"><p className="text-sm text-text-muted">Loading accepted import rows.</p></Panel>;
  }
  if (state.kind === "blocking_error") {
    return (
      <Panel actions={onFirstPage ? <Button onClick={onFirstPage} type="button" variant="secondary">Retry</Button> : undefined} title="Supplier products">
        <p className="text-sm text-status-failed">{state.message}</p>
      </Panel>
    );
  }
  return (
    <Panel
      actions={
        <div className="flex flex-wrap justify-end gap-2">
          {state.refresh === "failed" && onRetry ? <Button onClick={onRetry} type="button" variant="secondary">Retry</Button> : null}
          {onPreviousPage ? <Button onClick={onPreviousPage} type="button" variant="secondary">Previous page</Button> : null}
          {onNextPage ? <Button onClick={onNextPage} type="button" variant="secondary">Next page</Button> : null}
        </div>
      }
      description="Accepted supplier-product rows for the active tenant."
      title="Supplier products"
    >
      {state.refresh === "refreshing" ? (
        <p className="mb-3 flex items-center gap-2 text-sm text-text-muted"><RefreshCw aria-hidden="true" size={14} /> Loading requested page while preserving the current table.</p>
      ) : null}
      {state.refresh === "failed" ? <p className="mb-3 text-sm text-status-failed">{state.refreshMessage}</p> : null}
      {state.kind === "empty" ? (
        <p className="text-sm text-text-muted">Accepted import rows appear here after a supplier catalog import completes.</p>
      ) : (
        <ProductTable currentCursor={state.currentCursor} items={state.items} limit={state.limit} />
      )}
    </Panel>
  );
}
