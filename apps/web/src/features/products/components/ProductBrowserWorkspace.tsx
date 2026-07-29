"use client";

import { RefreshCw } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { Button, Panel } from "@/components/ui";
import { ApiClientError } from "@/lib/api-client";
import { useCurrentSession } from "@/lib/auth";

import { browseProducts } from "../api";
import {
  parseProductBrowserRoute,
  productBrowserRouteHref,
  productBrowserRouteKey,
  sameProductBrowserRoute,
  canonicalLifecycleStatuses,
  type ProductBrowserRoute,
} from "../state/product-browser-route";
import {
  beginProductBrowserRequest,
  failProductBrowserRequest,
  productErrorToIntent,
  productsIdleState,
  toProductBrowserReadyState,
  type ProductBrowserState,
  type ProductBrowserTransition,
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
  const urlRoute = parseProductBrowserRoute(searchParams);
  const urlRouteKey = productBrowserRouteKey(urlRoute);
  const [state, setState] = useState<ProductBrowserState>(() =>
    productsIdleState(session.allowedCapabilities, session.activeTenant.id),
  );
  const [routeStack, setRouteStack] = useState<ProductBrowserRoute[]>([]);
  const requestGeneration = useRef(0);
  const activeRequest = useRef<AbortController | null>(null);
  const lastRenderedRouteKey = useRef<string | null>(null);
  const activeTenantId = useRef(session.activeTenant.id);
  const canBrowse = session.allowedCapabilities.includes("catalog.product:read");

  useEffect(() => {
    const tenantChanged = activeTenantId.current !== session.activeTenant.id;
    if (tenantChanged) {
      activeTenantId.current = session.activeTenant.id;
      activeRequest.current?.abort();
      requestGeneration.current += 1;
      setRouteStack([]);
      lastRenderedRouteKey.current = null;
      setState(productsIdleState(session.allowedCapabilities, session.activeTenant.id, state));
    }
    if (!canBrowse) {
      activeRequest.current?.abort();
      requestGeneration.current += 1;
      setRouteStack([]);
      lastRenderedRouteKey.current = null;
      setState(productsIdleState(session.allowedCapabilities, session.activeTenant.id, state));
      return;
    }
    if (lastRenderedRouteKey.current === urlRouteKey) return;
    void runPage({
      direction: "replace",
      priorRoute: !tenantChanged && (state.kind === "ready" || state.kind === "empty") ? state.currentRoute : null,
      targetRoute: urlRoute,
    }, { commitUrl: false });
  }, [session.activeTenant.id, session.allowedCapabilities, urlRouteKey]);

  async function runPage(transition: ProductBrowserTransition, options: { readonly commitUrl: boolean } = { commitUrl: true }) {
    if (!canBrowse) return;
    const generation = requestGeneration.current + 1;
    requestGeneration.current = generation;
    activeRequest.current?.abort();
    const controller = new AbortController();
    activeRequest.current = controller;
    setState((current) => beginProductBrowserRequest(current, transition));
    try {
      const response = await browseProducts({
        cursor: transition.targetRoute.cursor,
        lifecycleStatuses: transition.targetRoute.lifecycleStatuses,
        limit: transition.targetRoute.limit,
        signal: controller.signal,
      });
      if (requestGeneration.current !== generation) return;
      setState(toProductBrowserReadyState(response, session.activeTenant.id, transition.targetRoute));
      setRouteStack((current) => {
        if (transition.direction === "next" && transition.priorRoute) return [...current, transition.priorRoute];
        if (transition.direction === "previous") return current.slice(0, -1);
        return [];
      });
      lastRenderedRouteKey.current = productBrowserRouteKey(transition.targetRoute);
      if (options.commitUrl) router.push(productBrowserRouteHref(transition.targetRoute));
    } catch (error) {
      if (error instanceof ApiClientError && error.kind === "aborted") return;
      if (productErrorToIntent(error).kind === "redirect_to_sign_in") {
        setState({ kind: "initial_loading", tenantId: session.activeTenant.id });
        setRouteStack([]);
        lastRenderedRouteKey.current = null;
        router.replace("/sign-in?returnTo=%2Fproducts");
        return;
      }
      if (productErrorToIntent(error).kind === "show_permission_denied") {
        setRouteStack([]);
        lastRenderedRouteKey.current = null;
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

  const currentRoute = (state.kind === "ready" || state.kind === "empty") ? state.currentRoute : urlRoute;
  const previousRoute = routeStack.length > 0 ? routeStack[routeStack.length - 1] : null;
  const retryTransition = (state.kind === "ready" || state.kind === "empty") ? state.pendingTransition : null;
  return (
    <div className="mx-auto flex w-full max-w-7xl flex-col gap-4">
      <ProductBrowserStateView
        onFirstPage={
          sameProductBrowserRoute(currentRoute, { cursor: null, lifecycleStatuses: currentRoute.lifecycleStatuses, limit: currentRoute.limit })
            ? undefined
            : () => runPage({
                direction: "replace",
                priorRoute: currentRoute,
                targetRoute: { cursor: null, lifecycleStatuses: currentRoute.lifecycleStatuses, limit: currentRoute.limit },
              })
        }
        onNextPage={
          (state.kind === "ready" || state.kind === "empty") && state.nextCursor
            ? () => runPage({
                direction: "next",
                priorRoute: state.currentRoute,
                targetRoute: { cursor: state.nextCursor, lifecycleStatuses: state.currentRoute.lifecycleStatuses, limit: state.currentRoute.limit },
              })
            : undefined
        }
        onPreviousPage={
          (state.kind === "ready" || state.kind === "empty") && previousRoute
            ? () => runPage({
                direction: "previous",
                priorRoute: state.currentRoute,
                targetRoute: previousRoute,
              })
            : undefined
        }
        onRetry={
          (state.kind === "ready" || state.kind === "empty") && state.refresh === "failed" && retryTransition
            ? () => runPage(retryTransition)
            : undefined
        }
        state={state}
        onLifecycleChange={(statuses) => runPage({
          direction: "replace",
          priorRoute: currentRoute,
          targetRoute: { cursor: null, lifecycleStatuses: statuses, limit: currentRoute.limit },
        })}
      />
    </div>
  );
}

export function ProductBrowserStateView({
  onFirstPage,
  onNextPage,
  onPreviousPage,
  onRetry,
  onLifecycleChange,
  state,
}: {
  readonly onFirstPage?: () => void;
  readonly onNextPage?: () => void;
  readonly onPreviousPage?: () => void;
  readonly onRetry?: () => void;
  readonly onLifecycleChange?: (statuses: readonly ("active" | "inactive" | "unknown")[]) => void;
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
      {(state.kind === "ready" || state.kind === "empty") && onLifecycleChange ? (
        <LifecycleControls selected={state.currentRoute.lifecycleStatuses} onChange={onLifecycleChange} />
      ) : null}
      {state.kind === "empty" ? (
        <p className="text-sm text-text-muted">Accepted import rows appear here after a supplier catalog import completes.</p>
      ) : (
        <ProductTable items={state.items} route={state.currentRoute} />
      )}
    </Panel>
  );
}

function LifecycleControls({
  onChange,
  selected,
}: {
  readonly onChange: (statuses: readonly ("active" | "inactive" | "unknown")[]) => void;
  readonly selected: readonly ("active" | "inactive" | "unknown")[];
}) {
  return (
    <div className="mb-3 flex flex-wrap gap-2" aria-label="Lifecycle filters">
      {(["active", "unknown", "inactive"] as const).map((status) => {
        const active = selected.includes(status);
        return (
          <button
            className={`border px-2 py-1 text-xs ${active ? "border-accent-deep bg-surface-subtle text-text-primary" : "border-border text-text-muted"}`}
            key={status}
            onClick={() => {
              const next = active ? selected.filter((item) => item !== status) : [...selected, status];
              onChange(canonicalLifecycleStatuses(next));
            }}
            type="button"
          >
            {status}
          </button>
        );
      })}
    </div>
  );
}
