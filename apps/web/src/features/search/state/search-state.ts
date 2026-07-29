import { ApiClientError } from "@/lib/api-client";

import type { SearchFilterOption, SearchResponse } from "../schemas/view-model";

const DEFAULT_SEARCH_LIFECYCLE_STATUSES = ["active", "unknown"] as const;

export type SearchFilters = {
  readonly brand: readonly string[];
  readonly category: readonly string[];
  readonly currency: string | null;
  readonly minPrice: string | null;
  readonly maxPrice: string | null;
  readonly lifecycleStatuses: readonly ("active" | "inactive" | "unknown")[];
};

export type SearchRequestState = {
  readonly query: string;
  readonly filters: SearchFilters;
  readonly cursor: string | null;
};

export type SearchFilterField = "brand" | "category" | "currency";

export type SearchFilterOptionFieldState = {
  readonly generation: number;
  readonly query: string;
  readonly status: "idle" | "loading" | "ready" | "empty" | "failed";
  readonly items: readonly SearchFilterOption[];
};

export type SearchFilterOptionState = Record<SearchFilterField, SearchFilterOptionFieldState>;

export type SearchFeatureState =
  | { readonly kind: "idle"; readonly tenantId: string }
  | { readonly kind: "permission_denied"; readonly tenantId: string; readonly message: string }
  | { readonly kind: "initial_loading"; readonly tenantId: string; readonly query: string }
  | { readonly kind: "blocking_error"; readonly tenantId: string; readonly query: string; readonly message: string }
  | {
      readonly kind: "ready" | "zero_results";
      readonly tenantId: string;
      readonly query: SearchResponse["query"];
      readonly filters: SearchFilters;
      readonly renderedRequest: SearchRequestState;
      readonly pendingRequest: SearchRequestState | null;
      readonly mode: SearchResponse["mode"];
      readonly configuration: SearchResponse["configuration"];
      readonly items: SearchResponse["items"];
      readonly nextCursor: string | null;
      readonly refresh: "idle" | "searching" | "paging" | "failed";
      readonly refreshMessage?: string;
    };

export function searchIdleState(
  allowedCapabilities: readonly string[],
  tenantId: string,
  previous?: SearchFeatureState,
): SearchFeatureState {
  if (!allowedCapabilities.includes("catalog.product:read")) {
    return {
      kind: "permission_denied",
      tenantId,
      message: "catalog.product:read is required to search supplier products.",
    };
  }
  if (previous && "tenantId" in previous && previous.tenantId !== tenantId) {
    return { kind: "idle", tenantId };
  }
  return { kind: "idle", tenantId };
}

export function clearFilters(): SearchFilters {
  return { brand: [], category: [], currency: null, minPrice: null, maxPrice: null, lifecycleStatuses: DEFAULT_SEARCH_LIFECYCLE_STATUSES };
}

export function initialFilterOptionState(): SearchFilterOptionState {
  return {
    brand: { generation: 0, query: "", status: "idle", items: [] },
    category: { generation: 0, query: "", status: "idle", items: [] },
    currency: { generation: 0, query: "", status: "idle", items: [] },
  };
}

export function beginFilterOptionRequest(
  state: SearchFilterOptionState,
  field: SearchFilterField,
  query: string,
): SearchFilterOptionState {
  const current = state[field];
  return {
    ...state,
    [field]: {
      ...current,
      generation: current.generation + 1,
      query,
      status: "loading",
    },
  };
}

export function applyFilterOptionResponse(
  state: SearchFilterOptionState,
  field: SearchFilterField,
  generation: number,
  query: string,
  items: readonly SearchFilterOption[],
): SearchFilterOptionState {
  const current = state[field];
  if (current.generation !== generation || current.query !== query) return state;
  return {
    ...state,
    [field]: {
      generation,
      query,
      status: items.length === 0 ? "empty" : "ready",
      items,
    },
  };
}

export function failFilterOptionRequest(
  state: SearchFilterOptionState,
  field: SearchFilterField,
  generation: number,
  query: string,
): SearchFilterOptionState {
  const current = state[field];
  if (current.generation !== generation || current.query !== query) return state;
  return {
    ...state,
    [field]: { ...current, status: "failed" },
  };
}

export function toSearchReadyState(
  response: SearchResponse,
  requestOrCursor: SearchRequestState | string | null = null,
  filters: SearchFilters = clearFilters(),
): SearchFeatureState {
  const renderedRequest =
    typeof requestOrCursor === "object" && requestOrCursor !== null
      ? requestOrCursor
      : {
          query: response.query.submitted,
          filters,
          cursor: requestOrCursor,
        };
  return {
    kind: response.items.length === 0 ? "zero_results" : "ready",
    tenantId: "",
    query: response.query,
    filters: renderedRequest.filters,
    renderedRequest,
    pendingRequest: null,
    mode: response.mode,
    configuration: response.configuration,
    items: response.items,
    nextCursor: response.nextCursor,
    refresh: "idle",
  };
}

export function beginSearchRequest(
  current: SearchFeatureState,
  requestOrQuery: SearchRequestState | string,
  reason: "initial" | "changed_query" | "paging",
): SearchFeatureState {
  const request =
    typeof requestOrQuery === "string"
      ? { query: requestOrQuery, filters: clearFilters(), cursor: reason === "paging" && (current.kind === "ready" || current.kind === "zero_results") ? current.nextCursor : null }
      : requestOrQuery;
  if (current.kind === "ready" || current.kind === "zero_results") {
    return {
      ...current,
      refresh: reason === "paging" ? "paging" : "searching",
      pendingRequest: request,
      refreshMessage: undefined,
    };
  }
  return { kind: "initial_loading", tenantId: current.tenantId, query: request.query };
}

export function failSearchRequest(current: SearchFeatureState, message: string): SearchFeatureState {
  if (current.kind === "ready" || current.kind === "zero_results") {
    return { ...current, refresh: "failed", refreshMessage: message };
  }
  const query = current.kind === "initial_loading" || current.kind === "blocking_error" ? current.query : "";
  return { kind: "blocking_error", tenantId: current.tenantId, query, message };
}

export function restartSearchFromFirstPage(current: SearchFeatureState): SearchFeatureState {
  if (current.kind === "ready" || current.kind === "zero_results") {
    return { ...current, pendingRequest: null, nextCursor: null, refresh: "idle" };
  }
  return current;
}

export type SearchFailureIntent =
  | { readonly kind: "unauthenticated" }
  | { readonly kind: "forbidden"; readonly message: string }
  | { readonly kind: "general_failure"; readonly message: string };

export function searchErrorToIntent(error: unknown): SearchFailureIntent {
  if (error instanceof ApiClientError && error.kind === "unauthenticated") {
    return { kind: "unauthenticated" };
  }
  if (error instanceof ApiClientError && error.kind === "forbidden") {
    return { kind: "forbidden", message: "You do not have permission to search supplier products." };
  }
  if (error instanceof ApiClientError && error.kind === "validation") {
    return { kind: "general_failure", message: error.message };
  }
  return { kind: "general_failure", message: "Search results could not be loaded." };
}

export function applySearchFailure(
  current: SearchFeatureState,
  error: unknown,
): { readonly kind: "redirect_to_sign_in" } | { readonly kind: "state"; readonly state: SearchFeatureState } {
  const intent = searchErrorToIntent(error);
  if (intent.kind === "unauthenticated") {
    return { kind: "redirect_to_sign_in" };
  }
  if (intent.kind === "forbidden") {
    return {
      kind: "state",
      state: {
        kind: "permission_denied",
        tenantId: current.tenantId,
        message: intent.message,
      },
    };
  }
  return { kind: "state", state: failSearchRequest(current, intent.message) };
}

export type SearchRouteState = {
  readonly query: string;
  readonly filters?: SearchFilters;
  readonly cursor: string | null;
};

export function normalizeFilterValue(value: string): string {
  return value.trim().replace(/\s+/g, " ").toLowerCase();
}

export function addFilterValue(filters: SearchFilters, field: "brand" | "category", value: string): SearchFilters {
  const normalized = normalizeFilterValue(value);
  if (!normalized) return filters;
  return { ...filters, [field]: [...new Set([...filters[field], normalized])].sort() };
}

export function removeFilterValue(filters: SearchFilters, field: "brand" | "category", value: string): SearchFilters {
  const normalized = normalizeFilterValue(value);
  return { ...filters, [field]: filters[field].filter((item) => item !== normalized) };
}

export function filtersAreActive(filters: SearchFilters): boolean {
  return (
    filters.brand.length > 0 ||
    filters.category.length > 0 ||
    Boolean(filters.currency || filters.minPrice || filters.maxPrice)
    || filters.lifecycleStatuses.join(",") !== "active,unknown"
  );
}

export function searchFiltersAreValid(filters: SearchFilters): boolean {
  if ((filters.minPrice || filters.maxPrice) && !filters.currency) return false;
  if (filters.currency && !/^[A-Z]{3}$/.test(filters.currency)) return false;
  for (const price of [filters.minPrice, filters.maxPrice]) {
    if (price && !/^\d+(\.\d{1,2})?$/.test(price)) return false;
  }
  if (filters.minPrice && filters.maxPrice && Number(filters.maxPrice) < Number(filters.minPrice)) return false;
  return true;
}

export function routeStateFromParams(params: URLSearchParams): SearchRouteState {
  const filters = {
    brand: [...new Set(params.getAll("brand").map(normalizeFilterValue).filter(Boolean))].sort(),
    category: [...new Set(params.getAll("category").map(normalizeFilterValue).filter(Boolean))].sort(),
    currency: params.get("currency"),
    minPrice: params.get("minPrice"),
    maxPrice: params.get("maxPrice"),
    lifecycleStatuses: canonicalLifecycleStatuses(params.getAll("lifecycleStatus")),
  };
  return {
    query: params.get("q") ?? "",
    filters,
    cursor: params.get("cursor"),
  };
}

export function serializeRouteState(routeState: SearchRouteState): string {
  const params = new URLSearchParams();
  params.set("q", routeState.query);
  const filters = { ...clearFilters(), ...(routeState.filters ?? {}) };
  for (const category of [...filters.category].sort()) params.append("category", category);
  for (const brand of [...filters.brand].sort()) params.append("brand", brand);
  if (filters.currency) params.set("currency", filters.currency);
  if (filters.minPrice) params.set("minPrice", filters.minPrice);
  if (filters.maxPrice) params.set("maxPrice", filters.maxPrice);
  for (const status of filters.lifecycleStatuses) params.append("lifecycleStatus", status);
  if (routeState.cursor) params.set("cursor", routeState.cursor);
  return params.toString();
}

export function canonicalLifecycleStatuses(values: readonly string[]): readonly ("active" | "inactive" | "unknown")[] {
  const valid = new Set(["active", "inactive", "unknown"]);
  const statuses = [...new Set(values.map((value) => value.trim().toLowerCase()).filter((value) => valid.has(value)))] as (
    | "active"
    | "inactive"
    | "unknown"
  )[];
  return statuses.length > 0 ? statuses.sort() : DEFAULT_SEARCH_LIFECYCLE_STATUSES;
}

export function routeStateIdentity(routeState: SearchRouteState): string | null;
export function routeStateIdentity(query: string, cursor: string | null): string | null;
export function routeStateIdentity(queryOrRouteState: string | SearchRouteState, cursor: string | null = null): string | null {
  const routeState =
    typeof queryOrRouteState === "string"
      ? { query: queryOrRouteState, filters: clearFilters(), cursor }
      : { ...queryOrRouteState, filters: queryOrRouteState.filters ?? clearFilters() };
  if (!routeState.query.trim()) return null;
  return serializeRouteState({ ...routeState, cursor: routeState.cursor || null });
}

export function routeStateShouldLoad(routeState: SearchRouteState, lastRenderedIdentity: string | null): boolean {
  const nextIdentity = routeStateIdentity(routeState);
  return nextIdentity !== null && nextIdentity !== lastRenderedIdentity;
}
