"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Search } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { Button, Panel, StatusBadge } from "@/components/ui";
import { ApiClientError } from "@/lib/api-client";
import { useCurrentSession } from "@/lib/auth";

import { searchProducts } from "../api";
import type { SearchResponse, SearchResultItem } from "../schemas/view-model";
import {
  applySearchFailure,
  beginSearchRequest,
  routeStateIdentity,
  routeStateShouldLoad,
  searchIdleState,
  toSearchReadyState,
  type SearchFeatureState,
} from "../state/search-state";

export function SearchWorkspace() {
  const { session } = useCurrentSession();
  const router = useRouter();
  const searchParams = useSearchParams();
  const routeQuery = searchParams.get("q") ?? "";
  const routeCursor = searchParams.get("cursor");
  const [state, setState] = useState<SearchFeatureState>(() =>
    searchIdleState(session.allowedCapabilities, session.activeTenant.id),
  );
  const [inputValue, setInputValue] = useState(routeQuery);
  const stateRef = useRef(state);
  const requestGeneration = useRef(0);
  const activeRequest = useRef<AbortController | null>(null);
  const renderedRouteState = useRef<string | null>(null);
  const loadingRouteState = useRef<string | null>(null);
  const canSearch = session.allowedCapabilities.includes("catalog.product:read");

  useEffect(() => {
    stateRef.current = state;
  }, [state]);

  useEffect(() => {
    renderedRouteState.current = null;
    loadingRouteState.current = null;
    activeRequest.current?.abort();
    requestGeneration.current += 1;
    setState((current) => searchIdleState(session.allowedCapabilities, session.activeTenant.id, current));
  }, [session.activeTenant.id, session.allowedCapabilities]);

  useEffect(() => {
    setInputValue(routeQuery);
    const routeIdentity = routeStateIdentity(routeQuery, routeCursor);
    if (!routeIdentity) {
      activeRequest.current?.abort();
      requestGeneration.current += 1;
      renderedRouteState.current = null;
      loadingRouteState.current = null;
      setState(searchIdleState(session.allowedCapabilities, session.activeTenant.id));
      return;
    }
    if (
      canSearch &&
      routeStateShouldLoad({ query: routeQuery, cursor: routeCursor }, renderedRouteState.current) &&
      routeIdentity !== loadingRouteState.current
    ) {
      loadingRouteState.current = routeIdentity;
      const current = stateRef.current;
      const reason =
        current.kind === "ready" || current.kind === "zero_results"
          ? routeCursor
            ? "paging"
            : "changed_query"
          : "initial";
      void runSearch(routeQuery, routeCursor, reason, false);
    }
  }, [canSearch, routeCursor, routeQuery, session.activeTenant.id, session.allowedCapabilities]);

  function updateSearchUrl(query: string, cursor: string | null) {
    const params = new URLSearchParams();
    params.set("q", query);
    if (cursor) params.set("cursor", cursor);
    router.replace(`/search?${params.toString()}`);
  }

  async function runSearch(
    query: string,
    cursor: string | null,
    reason: "initial" | "changed_query" | "paging",
    updateUrl = true,
  ) {
    if (!canSearch || !query.trim()) return;
    const routeIdentity = routeStateIdentity(query, cursor);
    const generation = requestGeneration.current + 1;
    requestGeneration.current = generation;
    activeRequest.current?.abort();
    const controller = new AbortController();
    activeRequest.current = controller;
    setState((current) => beginSearchRequest(current, query, reason));
    try {
      const response = await searchProducts({ query, cursor, limit: 20, signal: controller.signal });
      if (requestGeneration.current !== generation) return;
      setState({ ...toSearchReadyState(response, cursor), tenantId: session.activeTenant.id });
      renderedRouteState.current = routeIdentity;
      loadingRouteState.current = null;
      if (updateUrl) updateSearchUrl(response.query.submitted, cursor);
    } catch (error) {
      if (error instanceof ApiClientError && error.kind === "aborted") return;
      if (requestGeneration.current === generation) {
        setState((current) => {
          const failure = applySearchFailure(current, error);
          if (failure.kind === "redirect_to_sign_in") {
            router.replace("/sign-in?returnTo=%2Fsearch");
            return searchIdleState(session.allowedCapabilities, session.activeTenant.id);
          }
          return failure.state;
        });
        loadingRouteState.current = null;
      }
    } finally {
      if (requestGeneration.current === generation) activeRequest.current = null;
    }
  }

  async function onSubmit(formData: FormData) {
    const query = String(formData.get("query") ?? "");
    setInputValue(query);
    await runSearch(query, null, state.kind === "ready" || state.kind === "zero_results" ? "changed_query" : "initial");
  }

  return (
    <div className="mx-auto flex w-full max-w-7xl flex-col gap-4">
      <Panel
        description="Tenant-scoped supplier-product search using the deterministic PostgreSQL lexical baseline."
        title="Search"
      >
        <form action={onSubmit} className="flex flex-col gap-3 sm:flex-row sm:items-end">
          <label className="flex min-w-0 flex-1 flex-col gap-1 text-sm font-medium text-text-secondary">
            Product query
            <input
              className="min-h-10 border border-border bg-surface px-3 py-2 text-sm text-text-primary"
              disabled={!canSearch}
              maxLength={200}
              name="query"
              onChange={(event) => setInputValue(event.currentTarget.value)}
              type="search"
              value={inputValue}
            />
          </label>
          <Button disabled={!canSearch || state.kind === "initial_loading"} type="submit">
            <Search aria-hidden="true" size={16} />
            Search
          </Button>
        </form>
      </Panel>
      <SearchStateView
        onNextPage={
          (state.kind === "ready" || state.kind === "zero_results") && state.nextCursor
            ? () => runSearch(state.query.submitted, state.nextCursor, "paging")
            : undefined
        }
        onRetry={
          state.kind === "blocking_error"
            ? () => runSearch(state.query, null, "initial")
            : (state.kind === "ready" || state.kind === "zero_results") && state.refresh === "failed"
            ? () => runSearch(state.query.submitted, state.requestedCursor, state.requestedCursor ? "paging" : "changed_query")
            : undefined
        }
        state={state}
      />
    </div>
  );
}

export function SearchStateView({
  onNextPage,
  onRetry,
  state,
}: {
  readonly onNextPage?: () => void;
  readonly onRetry?: () => void;
  readonly state: SearchFeatureState;
}) {
  if (state.kind === "idle") {
    return <Panel title="Ready to search"><p className="text-sm text-text-muted">Enter a supplier product query.</p></Panel>;
  }
  if (state.kind === "permission_denied") {
    return <Panel title="Permission required"><p className="text-sm text-text-muted">{state.message}</p></Panel>;
  }
  if (state.kind === "initial_loading") {
    return <Panel title="Searching"><p className="text-sm text-text-muted">Loading lexical results.</p></Panel>;
  }
  if (state.kind === "blocking_error") {
    return (
      <Panel title="Search unavailable">
        <p className="text-sm text-status-failed">{state.message}</p>
        {onRetry && (
          <div className="mt-3 flex justify-end border-t border-border pt-3">
            <Button onClick={onRetry} type="button" variant="secondary">Retry</Button>
          </div>
        )}
      </Panel>
    );
  }

  return (
    <Panel
      actions={<StatusBadge tone={state.refresh === "idle" ? "ready" : state.refresh === "failed" ? "failed" : "processing"}>Lexical baseline</StatusBadge>}
      description={`${state.configuration.id} / ${state.configuration.version}`}
      title={state.kind === "zero_results" ? `No results for ${state.query.submitted}` : `Results for ${state.query.submitted}`}
    >
      {state.refresh === "searching" && <p className="mb-3 text-sm text-text-muted">Refreshing results while preserving the current list.</p>}
      {state.refresh === "paging" && <p className="mb-3 text-sm text-text-muted">Loading the next page.</p>}
      {state.refresh === "failed" && <p className="mb-3 text-sm text-status-failed">{state.refreshMessage}</p>}
      {state.items.length > 0 && <SearchResultsTable items={state.items} />}
      <div className="mt-3 flex justify-end gap-2 border-t border-border pt-3">
        {onRetry && <Button onClick={onRetry} type="button" variant="secondary">Retry</Button>}
        {onNextPage && <Button onClick={onNextPage} type="button" variant="secondary">Next page</Button>}
      </div>
    </Panel>
  );
}

function SearchResultsTable({ items }: { readonly items: readonly SearchResultItem[] }) {
  return (
    <div className="overflow-x-auto">
      <table className="min-w-full text-left text-sm">
        <thead className="border-b border-border text-xs uppercase text-text-muted">
          <tr>
            <th className="py-2 pr-3">Rank</th>
            <th className="py-2 pr-3">Product</th>
            <th className="py-2 pr-3">SKU</th>
            <th className="py-2 pr-3">Price</th>
            <th className="py-2 pr-3">Evidence</th>
          </tr>
        </thead>
        <tbody>
          {items.map((item) => (
            <tr className="border-b border-border align-top last:border-0" key={item.productId}>
              <td className="py-3 pr-3">{item.position}</td>
              <td className="py-3 pr-3">
                <p className="font-medium text-text-primary">{item.title}</p>
                <p className="text-xs text-text-muted">{[item.brand, item.category].filter(Boolean).join(" / ")}</p>
              </td>
              <td className="py-3 pr-3 font-mono text-xs">{item.supplierSku}</td>
              <td className="py-3 pr-3">{`${item.price} ${item.currency}`}</td>
              <td className="py-3 pr-3">
                <SearchEvidence item={item} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function SearchEvidence({ item }: { readonly item: SearchResultItem }) {
  return (
    <div className="space-y-1 text-xs text-text-muted">
      <p>Matched fields: {item.matchedFields.join(", ")}</p>
      <p>Score: {item.score.toFixed(4)}</p>
      <p>{`Source: ${item.importId} row ${item.sourceRowNumber}`}</p>
    </div>
  );
}
