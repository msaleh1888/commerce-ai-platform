"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Search, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { Button, Panel, StatusBadge } from "@/components/ui";
import { ApiClientError } from "@/lib/api-client";
import { useCurrentSession } from "@/lib/auth";

import { searchFilterOptions, searchProducts } from "../api";
import type { SearchFilterOption, SearchResponse, SearchResultItem } from "../schemas/view-model";
import {
  addFilterValue,
  applySearchFailure,
  beginSearchRequest,
  clearFilters,
  filtersAreActive,
  removeFilterValue,
  routeStateFromParams,
  routeStateIdentity,
  routeStateShouldLoad,
  searchIdleState,
  searchFiltersAreValid,
  serializeRouteState,
  toSearchReadyState,
  type SearchFeatureState,
  type SearchFilters,
} from "../state/search-state";

export function SearchWorkspace() {
  const { session } = useCurrentSession();
  const router = useRouter();
  const searchParams = useSearchParams();
  const routeState = routeStateFromParams(searchParams);
  const [state, setState] = useState<SearchFeatureState>(() =>
    searchIdleState(session.allowedCapabilities, session.activeTenant.id),
  );
  const [inputValue, setInputValue] = useState(routeState.query);
  const [draftFilters, setDraftFilters] = useState<SearchFilters>(routeState.filters ?? clearFilters());
  const [filterError, setFilterError] = useState<string | null>(null);
  const [filterOptions, setFilterOptions] = useState<readonly SearchFilterOption[]>([]);
  const stateRef = useRef(state);
  const inputValueRef = useRef(inputValue);
  const draftFiltersRef = useRef(draftFilters);
  const requestGeneration = useRef(0);
  const activeRequest = useRef<AbortController | null>(null);
  const renderedRouteState = useRef<string | null>(null);
  const loadingRouteState = useRef<string | null>(null);
  const syncedRouteState = useRef<string | null>(null);
  const canSearch = session.allowedCapabilities.includes("catalog.product:read");

  useEffect(() => {
    stateRef.current = state;
  }, [state]);

  useEffect(() => {
    draftFiltersRef.current = draftFilters;
  }, [draftFilters]);

  useEffect(() => {
    renderedRouteState.current = null;
    loadingRouteState.current = null;
    syncedRouteState.current = null;
    activeRequest.current?.abort();
    requestGeneration.current += 1;
    setState((current) => searchIdleState(session.allowedCapabilities, session.activeTenant.id, current));
  }, [session.activeTenant.id, session.allowedCapabilities]);

  useEffect(() => {
    const routeIdentity = routeStateIdentity(routeState);
    if (routeIdentity !== syncedRouteState.current) {
      inputValueRef.current = routeState.query;
      setInputValue(routeState.query);
      replaceDraftFilters(routeState.filters ?? clearFilters());
      syncedRouteState.current = routeIdentity;
    }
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
      routeStateShouldLoad(routeState, renderedRouteState.current) &&
      routeIdentity !== loadingRouteState.current
    ) {
      loadingRouteState.current = routeIdentity;
      const current = stateRef.current;
      const reason =
        current.kind === "ready" || current.kind === "zero_results"
          ? routeState.cursor
            ? "paging"
            : "changed_query"
          : "initial";
      void runSearch(routeState.query, routeState.filters ?? clearFilters(), routeState.cursor, reason, false);
    }
  }, [canSearch, searchParams, session.activeTenant.id, session.allowedCapabilities]);

  function updateSearchUrl(query: string, filters: SearchFilters, cursor: string | null) {
    window.history.pushState(null, "", `/search?${serializeRouteState({ query, filters, cursor })}`);
  }

  function replaceDraftFilters(filters: SearchFilters) {
    draftFiltersRef.current = filters;
    setDraftFilters(filters);
  }

  function updateDraftFilters(updater: (current: SearchFilters) => SearchFilters) {
    const next = updater(draftFiltersRef.current);
    draftFiltersRef.current = next;
    setDraftFilters(next);
  }

  async function runSearch(
    query: string,
    filters: SearchFilters,
    cursor: string | null,
    reason: "initial" | "changed_query" | "paging",
    updateUrl = true,
  ) {
    if (!canSearch || !query.trim()) return;
    const routeIdentity = routeStateIdentity({ query, filters, cursor });
    const generation = requestGeneration.current + 1;
    requestGeneration.current = generation;
    activeRequest.current?.abort();
    const controller = new AbortController();
    activeRequest.current = controller;
    setState((current) => beginSearchRequest(current, query, reason));
    try {
      const response = await searchProducts({ query, filters, cursor, limit: 20, signal: controller.signal });
      if (requestGeneration.current !== generation) return;
      setState({ ...toSearchReadyState(response, cursor, filters), tenantId: session.activeTenant.id });
      renderedRouteState.current = routeIdentity;
      loadingRouteState.current = null;
      if (updateUrl) updateSearchUrl(response.query.submitted, filters, cursor);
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
    inputValueRef.current = query;
    setInputValue(query);
    await runSearch(query, draftFiltersRef.current, null, state.kind === "ready" || state.kind === "zero_results" ? "changed_query" : "initial");
  }

  async function loadOptions(field: "brand" | "category" | "currency", q: string) {
    if (!canSearch) return;
    try {
      const response = await searchFilterOptions({ field, q, limit: 20 });
      setFilterOptions(response.items);
    } catch {
      setFilterOptions([]);
    }
  }

  function applyFilters() {
    const filters = draftFiltersRef.current;
    if (!searchFiltersAreValid(filters)) {
      setFilterError("Select a valid currency before price filters and keep prices non-negative with at most two decimals.");
      return;
    }
    setFilterError(null);
    void runSearch(inputValueRef.current, filters, null, state.kind === "ready" || state.kind === "zero_results" ? "changed_query" : "initial");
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
              onChange={(event) => {
                inputValueRef.current = event.currentTarget.value;
                setInputValue(event.currentTarget.value);
              }}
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
      <Panel title="Filters">
        <div className="grid gap-3 lg:grid-cols-[1fr_1fr_160px_160px_160px_auto] lg:items-end">
          <FilterTokenInput
            disabled={!canSearch}
            field="brand"
            filters={draftFilters}
            label="Brand"
            onAdd={(value) => updateDraftFilters((current) => addFilterValue(current, "brand", value))}
            onOptions={loadOptions}
            onRemove={(value) => updateDraftFilters((current) => removeFilterValue(current, "brand", value))}
            options={filterOptions}
          />
          <FilterTokenInput
            disabled={!canSearch}
            field="category"
            filters={draftFilters}
            label="Category"
            onAdd={(value) => updateDraftFilters((current) => addFilterValue(current, "category", value))}
            onOptions={loadOptions}
            onRemove={(value) => updateDraftFilters((current) => removeFilterValue(current, "category", value))}
            options={filterOptions}
          />
          <label className="flex flex-col gap-1 text-sm font-medium text-text-secondary">
            Currency
            <input
              className="min-h-10 border border-border bg-surface px-3 py-2 text-sm uppercase text-text-primary"
              disabled={!canSearch}
              list="search-currency-options"
              maxLength={3}
              onBlur={(event) => void loadOptions("currency", event.currentTarget.value)}
              onChange={(event) => {
                const currency = event.currentTarget.value.toUpperCase() || null;
                updateDraftFilters((current) => ({ ...current, currency }));
              }}
              value={draftFilters.currency ?? ""}
            />
          </label>
          <label className="flex flex-col gap-1 text-sm font-medium text-text-secondary">
            Minimum price
            <input
              className="min-h-10 border border-border bg-surface px-3 py-2 text-sm text-text-primary"
              disabled={!canSearch}
              inputMode="decimal"
              onChange={(event) => {
                const minPrice = event.currentTarget.value || null;
                updateDraftFilters((current) => ({ ...current, minPrice }));
              }}
              value={draftFilters.minPrice ?? ""}
            />
          </label>
          <label className="flex flex-col gap-1 text-sm font-medium text-text-secondary">
            Maximum price
            <input
              className="min-h-10 border border-border bg-surface px-3 py-2 text-sm text-text-primary"
              disabled={!canSearch}
              inputMode="decimal"
              onChange={(event) => {
                const maxPrice = event.currentTarget.value || null;
                updateDraftFilters((current) => ({ ...current, maxPrice }));
              }}
              value={draftFilters.maxPrice ?? ""}
            />
          </label>
          <div className="flex flex-wrap gap-2">
            <Button disabled={!canSearch || state.kind === "initial_loading"} onClick={applyFilters} type="button">
              Apply filters
            </Button>
            {filtersAreActive(draftFilters) && (
              <Button
                onClick={() => {
                  const emptyFilters = clearFilters();
                  replaceDraftFilters(emptyFilters);
                  setFilterError(null);
                  void runSearch(inputValue, emptyFilters, null, state.kind === "ready" || state.kind === "zero_results" ? "changed_query" : "initial");
                }}
                type="button"
                variant="secondary"
              >
                Clear all
              </Button>
            )}
          </div>
        </div>
        <datalist id="search-currency-options">
          {filterOptions.filter((option) => option.field === "currency").map((option) => (
            <option key={option.normalizedKey} value={option.normalizedKey} />
          ))}
        </datalist>
        {filterError && <p className="mt-3 text-sm text-status-failed">{filterError}</p>}
      </Panel>
      <SearchStateView
        onNextPage={
          (state.kind === "ready" || state.kind === "zero_results") && state.nextCursor
            ? () => runSearch(state.query.submitted, state.filters, state.nextCursor, "paging")
            : undefined
        }
        onRetry={
          state.kind === "blocking_error"
            ? () => runSearch(state.query, draftFilters, null, "initial")
            : (state.kind === "ready" || state.kind === "zero_results") && state.refresh === "failed"
            ? () => runSearch(state.query.submitted, state.filters, state.requestedCursor, state.requestedCursor ? "paging" : "changed_query")
            : undefined
        }
        state={state}
      />
    </div>
  );
}

function FilterTokenInput({
  disabled,
  field,
  filters,
  label,
  onAdd,
  onOptions,
  onRemove,
  options,
}: {
  readonly disabled: boolean;
  readonly field: "brand" | "category";
  readonly filters: SearchFilters;
  readonly label: string;
  readonly onAdd: (value: string) => void;
  readonly onOptions: (field: "brand" | "category" | "currency", q: string) => void;
  readonly onRemove: (value: string) => void;
  readonly options: readonly SearchFilterOption[];
}) {
  const [value, setValue] = useState("");
  const valueRef = useRef("");
  const values = filters[field];
  const listId = `search-${field}-options`;
  return (
    <div className="min-w-0">
      <label className="flex flex-col gap-1 text-sm font-medium text-text-secondary">
        {label}
        <div className="flex gap-2">
          <input
            className="min-h-10 min-w-0 flex-1 border border-border bg-surface px-3 py-2 text-sm text-text-primary"
            disabled={disabled}
            list={listId}
            onBlur={() => onOptions(field, value)}
            onChange={(event) => {
              valueRef.current = event.currentTarget.value;
              setValue(event.currentTarget.value);
            }}
            value={value}
          />
          <Button
            disabled={disabled || !value.trim()}
            onClick={() => {
              onAdd(valueRef.current);
              valueRef.current = "";
              setValue("");
            }}
            type="button"
            variant="secondary"
          >
            Add
          </Button>
        </div>
      </label>
      <datalist id={listId}>
        {options.filter((option) => option.field === field).map((option) => (
          <option key={option.normalizedKey} value={option.displayValue} />
        ))}
      </datalist>
      {values.length > 0 && (
        <div className="mt-2 flex flex-wrap gap-2">
          {values.map((item) => (
            <button
              className="inline-flex min-h-8 items-center gap-1 border border-border bg-surface px-2 text-xs text-text-secondary"
              disabled={disabled}
              key={item}
              onClick={() => onRemove(item)}
              type="button"
            >
              {item}
              <X aria-hidden="true" size={14} />
            </button>
          ))}
        </div>
      )}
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
      {filtersAreActive(state.filters) && <ActiveFilterSummary filters={state.filters} />}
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

function ActiveFilterSummary({ filters }: { readonly filters: SearchFilters }) {
  const chips = [
    ...filters.category.map((value) => `Category: ${value}`),
    ...filters.brand.map((value) => `Brand: ${value}`),
    filters.currency ? `Currency: ${filters.currency}` : null,
    filters.minPrice ? `Minimum price: ${filters.minPrice}` : null,
    filters.maxPrice ? `Maximum price: ${filters.maxPrice}` : null,
  ].filter((value): value is string => Boolean(value));
  return (
    <div className="mb-3 flex flex-wrap gap-2" aria-label="Active filters">
      {chips.map((chip) => (
        <span className="border border-border bg-surface px-2 py-1 text-xs text-text-secondary" key={chip}>
          {chip}
        </span>
      ))}
    </div>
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
