import { ApiClientError } from "@/lib/api-client";

import type { SearchResponse } from "../schemas/view-model";

export type SearchFeatureState =
  | { readonly kind: "idle"; readonly tenantId: string }
  | { readonly kind: "permission_denied"; readonly tenantId: string; readonly message: string }
  | { readonly kind: "initial_loading"; readonly tenantId: string; readonly query: string }
  | { readonly kind: "blocking_error"; readonly tenantId: string; readonly query: string; readonly message: string }
  | {
      readonly kind: "ready" | "zero_results";
      readonly tenantId: string;
      readonly query: SearchResponse["query"];
      readonly mode: SearchResponse["mode"];
      readonly configuration: SearchResponse["configuration"];
      readonly items: SearchResponse["items"];
      readonly nextCursor: string | null;
      readonly requestedCursor: string | null;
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

export function toSearchReadyState(response: SearchResponse, requestedCursor: string | null = null): SearchFeatureState {
  return {
    kind: response.items.length === 0 ? "zero_results" : "ready",
    tenantId: "",
    query: response.query,
    mode: response.mode,
    configuration: response.configuration,
    items: response.items,
    nextCursor: response.nextCursor,
    requestedCursor,
    refresh: "idle",
  };
}

export function beginSearchRequest(
  current: SearchFeatureState,
  query: string,
  reason: "initial" | "changed_query" | "paging",
): SearchFeatureState {
  if (current.kind === "ready" || current.kind === "zero_results") {
    return {
      ...current,
      refresh: reason === "paging" ? "paging" : "searching",
      requestedCursor: reason === "paging" ? current.nextCursor : null,
    };
  }
  return { kind: "initial_loading", tenantId: current.tenantId, query };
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
    return { ...current, requestedCursor: null, nextCursor: null, refresh: "idle" };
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
  readonly cursor: string | null;
};

export function routeStateIdentity(query: string, cursor: string | null): string | null {
  if (!query.trim()) return null;
  return JSON.stringify({ query, cursor: cursor || null });
}

export function routeStateShouldLoad(routeState: SearchRouteState, lastRenderedIdentity: string | null): boolean {
  const nextIdentity = routeStateIdentity(routeState.query, routeState.cursor);
  return nextIdentity !== null && nextIdentity !== lastRenderedIdentity;
}
