"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Search, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";

import { Button, Panel, StatusBadge } from "@/components/ui";
import { ApiClientError } from "@/lib/api-client";
import { useCurrentSession } from "@/lib/auth";

import { searchFilterOptions, searchProducts } from "../api";
import type { SearchFilterOption, SearchResponse, SearchResultItem } from "../schemas/view-model";
import {
  addFilterValue,
  applyFilterOptionResponse,
  applySearchFailure,
  beginFilterOptionRequest,
  beginSearchRequest,
  clearFilters,
  canonicalLifecycleStatuses,
  failFilterOptionRequest,
  filtersAreActive,
  initialFilterOptionState,
  removeFilterValue,
  routeStateFromParams,
  routeStateIdentity,
  routeStateShouldLoad,
  searchIdleState,
  searchFiltersAreValid,
  serializeRouteState,
  toSearchReadyState,
  type SearchFeatureState,
  type SearchFilterField,
  type SearchFilterOptionFieldState,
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
  const [filterOptions, setFilterOptions] = useState(initialFilterOptionState);
  const stateRef = useRef(state);
  const filterOptionsRef = useRef(filterOptions);
  const inputValueRef = useRef(inputValue);
  const draftFiltersRef = useRef(draftFilters);
  const requestGeneration = useRef(0);
  const activeRequest = useRef<AbortController | null>(null);
  const optionRequests = useRef<Record<SearchFilterField, AbortController | null>>({
    brand: null,
    category: null,
    currency: null,
  });
  const renderedRouteState = useRef<string | null>(null);
  const loadingRouteState = useRef<string | null>(null);
  const syncedRouteState = useRef<string | null>(null);
  const canSearch = session.allowedCapabilities.includes("catalog.product:read");

  useEffect(() => {
    stateRef.current = state;
  }, [state]);

  useEffect(() => {
    filterOptionsRef.current = filterOptions;
  }, [filterOptions]);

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
    const request = { query, filters, cursor };
    setState((current) => beginSearchRequest(current, request, reason));
    try {
      const response = await searchProducts({ query, filters, cursor, limit: 20, signal: controller.signal });
      if (requestGeneration.current !== generation) return;
      setState({ ...toSearchReadyState(response, request), tenantId: session.activeTenant.id });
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

  const loadOptions = useCallback(async (field: SearchFilterField, q: string) => {
    if (!canSearch) return;
    optionRequests.current[field]?.abort();
    const controller = new AbortController();
    optionRequests.current[field] = controller;
    const query = q.trim();
    const generation = filterOptionsRef.current[field].generation + 1;
    const loading = beginFilterOptionRequest(filterOptionsRef.current, field, query);
    filterOptionsRef.current = loading;
    setFilterOptions(loading);
    try {
      const response = await searchFilterOptions({ field, q: query, limit: 20, signal: controller.signal });
      if (optionRequests.current[field] !== controller) return;
      const next = applyFilterOptionResponse(filterOptionsRef.current, field, generation, query, response.items);
      filterOptionsRef.current = next;
      setFilterOptions(next);
    } catch (error) {
      if (error instanceof ApiClientError && error.kind === "aborted") return;
      const next = failFilterOptionRequest(filterOptionsRef.current, field, generation, query);
      filterOptionsRef.current = next;
      setFilterOptions(next);
    } finally {
      if (optionRequests.current[field] === controller) optionRequests.current[field] = null;
    }
  }, [canSearch]);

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
            optionState={filterOptions.brand}
          />
          <FilterTokenInput
            disabled={!canSearch}
            field="category"
            filters={draftFilters}
            label="Category"
            onAdd={(value) => updateDraftFilters((current) => addFilterValue(current, "category", value))}
            onOptions={loadOptions}
            onRemove={(value) => updateDraftFilters((current) => removeFilterValue(current, "category", value))}
            optionState={filterOptions.category}
          />
          <CurrencyCombobox
            disabled={!canSearch}
            onOptions={loadOptions}
            onSelect={(value) => updateDraftFilters((current) => ({ ...current, currency: value }))}
            optionState={filterOptions.currency}
            value={draftFilters.currency ?? ""}
          />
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
                  void runSearch(inputValueRef.current, emptyFilters, null, state.kind === "ready" || state.kind === "zero_results" ? "changed_query" : "initial");
                }}
                type="button"
                variant="secondary"
              >
                Clear all
              </Button>
            )}
          </div>
        </div>
        <LifecycleFilterControls
          selected={draftFilters.lifecycleStatuses}
          onChange={(lifecycleStatuses) => updateDraftFilters((current) => ({ ...current, lifecycleStatuses }))}
        />
        {filterError && <p className="mt-3 text-sm text-status-failed">{filterError}</p>}
      </Panel>
      <SearchStateView
        onNextPage={
          (state.kind === "ready" || state.kind === "zero_results") && state.nextCursor
            ? () => runSearch(state.renderedRequest.query, state.renderedRequest.filters, state.nextCursor, "paging")
            : undefined
        }
        onRetry={
          state.kind === "blocking_error"
            ? () => runSearch(state.query, draftFiltersRef.current, null, "initial")
            : (state.kind === "ready" || state.kind === "zero_results") && state.refresh === "failed"
            ? () => state.pendingRequest && runSearch(
                state.pendingRequest.query,
                state.pendingRequest.filters,
                state.pendingRequest.cursor,
                state.pendingRequest.cursor ? "paging" : "changed_query",
              )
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
  optionState,
}: {
  readonly disabled: boolean;
  readonly field: "brand" | "category";
  readonly filters: SearchFilters;
  readonly label: string;
  readonly onAdd: (value: string) => void;
  readonly onOptions: (field: SearchFilterField, q: string) => void;
  readonly onRemove: (value: string) => void;
  readonly optionState: SearchFilterOptionFieldState;
}) {
  const [value, setValue] = useState("");
  const [open, setOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(0);
  const valueRef = useRef("");
  const values = filters[field];
  const listId = `search-${field}-listbox`;
  const debounce = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    if (!open || disabled) return;
    if (debounce.current) clearTimeout(debounce.current);
    debounce.current = setTimeout(() => onOptions(field, value), 180);
    return () => {
      if (debounce.current) clearTimeout(debounce.current);
    };
  }, [disabled, field, onOptions, open, value]);

  function selectOption(option: SearchFilterOption) {
    onAdd(option.normalizedKey);
    valueRef.current = "";
    setValue("");
    setOpen(false);
    setActiveIndex(0);
  }

  function addTypedValue() {
    onAdd(valueRef.current);
    valueRef.current = "";
    setValue("");
    setOpen(false);
  }

  return (
    <div className="min-w-0">
      <label className="flex flex-col gap-1 text-sm font-medium text-text-secondary">
        {label}
        <div className="flex gap-2">
          <input
            aria-autocomplete="list"
            aria-controls={listId}
            aria-expanded={open}
            aria-haspopup="listbox"
            className="min-h-10 min-w-0 flex-1 border border-border bg-surface px-3 py-2 text-sm text-text-primary"
            disabled={disabled}
            onBlur={() => setTimeout(() => setOpen(false), 120)}
            onChange={(event) => {
              valueRef.current = event.currentTarget.value;
              setValue(event.currentTarget.value);
              setOpen(true);
              setActiveIndex(0);
            }}
            onFocus={() => {
              setOpen(true);
              onOptions(field, valueRef.current);
            }}
            onKeyDown={(event) => {
              if (event.key === "ArrowDown") {
                event.preventDefault();
                setOpen(true);
                setActiveIndex((current) => Math.min(current + 1, Math.max(optionState.items.length - 1, 0)));
              }
              if (event.key === "ArrowUp") {
                event.preventDefault();
                setActiveIndex((current) => Math.max(current - 1, 0));
              }
              if (event.key === "Escape") {
                setOpen(false);
              }
              if (event.key === "Enter") {
                event.preventDefault();
                const option = optionState.items[activeIndex];
                if (open && option) {
                  selectOption(option);
                } else {
                  addTypedValue();
                }
              }
            }}
            role="combobox"
            value={value}
          />
          <Button
            disabled={disabled || !value.trim()}
            onClick={addTypedValue}
            type="button"
            variant="secondary"
          >
            Add
          </Button>
        </div>
      </label>
      {open && (
        <FilterOptionList
          activeIndex={activeIndex}
          listId={listId}
          onSelect={selectOption}
          optionState={optionState}
        />
      )}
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

function CurrencyCombobox({
  disabled,
  onOptions,
  onSelect,
  optionState,
  value,
}: {
  readonly disabled: boolean;
  readonly onOptions: (field: SearchFilterField, q: string) => void;
  readonly onSelect: (value: string | null) => void;
  readonly optionState: SearchFilterOptionFieldState;
  readonly value: string;
}) {
  const [open, setOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(0);
  const listId = "search-currency-listbox";
  const debounce = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    if (!open || disabled) return;
    if (debounce.current) clearTimeout(debounce.current);
    debounce.current = setTimeout(() => onOptions("currency", value), 180);
    return () => {
      if (debounce.current) clearTimeout(debounce.current);
    };
  }, [disabled, onOptions, open, value]);

  function selectOption(option: SearchFilterOption) {
    onSelect(option.normalizedKey);
    setOpen(false);
    setActiveIndex(0);
  }

  return (
    <div className="min-w-0">
      <label className="flex flex-col gap-1 text-sm font-medium text-text-secondary">
        Currency
        <input
          aria-autocomplete="list"
          aria-controls={listId}
          aria-expanded={open}
          aria-haspopup="listbox"
          className="min-h-10 border border-border bg-surface px-3 py-2 text-sm uppercase text-text-primary"
          disabled={disabled}
          maxLength={3}
          onBlur={() => setTimeout(() => setOpen(false), 120)}
          onChange={(event) => {
            onSelect(event.currentTarget.value.toUpperCase() || null);
            setOpen(true);
            setActiveIndex(0);
          }}
          onFocus={() => {
            setOpen(true);
            onOptions("currency", value);
          }}
          onKeyDown={(event) => {
            if (event.key === "ArrowDown") {
              event.preventDefault();
              setOpen(true);
              setActiveIndex((current) => Math.min(current + 1, Math.max(optionState.items.length - 1, 0)));
            }
            if (event.key === "ArrowUp") {
              event.preventDefault();
              setActiveIndex((current) => Math.max(current - 1, 0));
            }
            if (event.key === "Escape") setOpen(false);
            if (event.key === "Enter") {
              const option = optionState.items[activeIndex];
              if (open && option) {
                event.preventDefault();
                selectOption(option);
              }
            }
          }}
          role="combobox"
          value={value}
        />
      </label>
      {open && (
        <FilterOptionList
          activeIndex={activeIndex}
          listId={listId}
          onSelect={selectOption}
          optionState={optionState}
        />
      )}
    </div>
  );
}

function FilterOptionList({
  activeIndex,
  listId,
  onSelect,
  optionState,
}: {
  readonly activeIndex: number;
  readonly listId: string;
  readonly onSelect: (option: SearchFilterOption) => void;
  readonly optionState: SearchFilterOptionFieldState;
}) {
  return (
    <div className="relative">
      <div
        className="absolute z-20 mt-1 max-h-56 w-full overflow-auto border border-border bg-surface shadow-lg"
        id={listId}
        role="listbox"
      >
        {optionState.status === "loading" && <div className="px-3 py-2 text-sm text-text-muted">Loading options.</div>}
        {optionState.status === "empty" && <div className="px-3 py-2 text-sm text-text-muted">No options found.</div>}
        {optionState.status === "failed" && <div className="px-3 py-2 text-sm text-status-failed">Options could not be loaded.</div>}
        {optionState.items.map((option, index) => (
          <button
            aria-selected={index === activeIndex}
            className={`block w-full px-3 py-2 text-left text-sm ${index === activeIndex ? "bg-surface-subtle text-text-primary" : "text-text-secondary"}`}
            key={`${option.field}-${option.normalizedKey}`}
            onMouseDown={(event) => {
              event.preventDefault();
              onSelect(option);
            }}
            role="option"
            type="button"
          >
            {option.displayValue}
          </button>
        ))}
      </div>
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
    filters.lifecycleStatuses.join(",") !== "active,unknown" ? `Lifecycle: ${filters.lifecycleStatuses.join(", ")}` : null,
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
    <>
      <div className="space-y-3 md:hidden">
        {items.map((item) => (
          <div className="border-b border-border pb-3 last:border-0" key={item.productId}>
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <p className="text-xs font-medium uppercase text-text-muted">Rank {item.position}</p>
                <p className="break-words font-medium text-text-primary">{item.title}</p>
                <p className="text-xs text-text-muted">{item.lifecycleStatus}</p>
                <p className="text-sm text-text-muted">{[item.brand, item.category].filter(Boolean).join(" / ")}</p>
              </div>
              <p className="shrink-0 text-right text-sm text-text-primary">{`${item.price} ${item.currency}`}</p>
            </div>
            <p className="mt-2 break-all font-mono text-xs text-text-secondary">{item.supplierSku}</p>
            <div className="mt-2">
              <SearchEvidence item={item} />
            </div>
          </div>
        ))}
      </div>
      <div className="hidden overflow-x-auto md:block">
        <table className="min-w-full text-left text-sm">
        <thead className="border-b border-border text-xs uppercase text-text-muted">
          <tr>
            <th className="py-2 pr-3">Rank</th>
            <th className="py-2 pr-3">Product</th>
            <th className="py-2 pr-3">SKU</th>
            <th className="py-2 pr-3">Price</th>
            <th className="py-2 pr-3">Lifecycle</th>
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
              <td className="py-3 pr-3">{item.lifecycleStatus}</td>
              <td className="py-3 pr-3">
                <SearchEvidence item={item} />
              </td>
            </tr>
          ))}
        </tbody>
        </table>
      </div>
    </>
  );
}

function SearchEvidence({ item }: { readonly item: SearchResultItem }) {
  return (
    <div className="space-y-1 text-xs text-text-muted">
      <p>Matched fields: {item.matchedFields.join(", ")}</p>
      <p>Score: {item.score.toFixed(4)}</p>
      <p>{`Source: ${item.catalogSourceDisplayName ?? "Unknown source"}`}</p>
      <p>{`${item.catalogSourceId} / ${item.importId} row ${item.sourceRowNumber}`}</p>
    </div>
  );
}

function LifecycleFilterControls({
  onChange,
  selected,
}: {
  readonly onChange: (statuses: readonly ("active" | "inactive" | "unknown")[]) => void;
  readonly selected: readonly ("active" | "inactive" | "unknown")[];
}) {
  return (
    <fieldset className="mt-3 flex flex-wrap gap-3 border-t border-border pt-3 text-sm text-text-secondary">
      <legend className="sr-only">Lifecycle</legend>
      {(["active", "unknown", "inactive"] as const).map((status) => (
        <label className="inline-flex items-center gap-2" key={status}>
          <input
            checked={selected.includes(status)}
            onChange={(event) => {
              const next = event.currentTarget.checked ? [...selected, status] : selected.filter((item) => item !== status);
              onChange(canonicalLifecycleStatuses(next));
            }}
            type="checkbox"
          />
          {status}
        </label>
      ))}
    </fieldset>
  );
}
