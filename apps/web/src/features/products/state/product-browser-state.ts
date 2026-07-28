import { ApiClientError } from "@/lib/api-client";

import type { ProductListResponse } from "../schemas/view-model";

export type ProductBrowserState =
  | { readonly kind: "initial_loading"; readonly tenantId: string }
  | { readonly kind: "permission_denied"; readonly tenantId: string; readonly message: string }
  | { readonly kind: "blocking_error"; readonly tenantId: string; readonly message: string }
  | {
      readonly kind: "ready" | "empty";
      readonly tenantId: string;
      readonly items: ProductListResponse["items"];
      readonly nextCursor: string | null;
      readonly currentCursor: string | null;
      readonly requestedCursor: string | null;
      readonly limit: number;
      readonly refresh: "idle" | "refreshing" | "failed";
      readonly refreshMessage?: string;
    };

export function productsIdleState(
  allowedCapabilities: readonly string[],
  tenantId: string,
  previous?: ProductBrowserState,
): ProductBrowserState {
  if (!allowedCapabilities.includes("catalog.product:read")) {
    return {
      kind: "permission_denied",
      tenantId,
      message: "catalog.product:read is required to browse supplier products.",
    };
  }
  if (previous && previous.tenantId !== tenantId) {
    return { kind: "initial_loading", tenantId };
  }
  return { kind: "initial_loading", tenantId };
}

export function toProductBrowserReadyState(
  response: ProductListResponse,
  tenantId: string,
  currentCursor: string | null,
): ProductBrowserState {
  return {
    kind: response.items.length === 0 ? "empty" : "ready",
    tenantId,
    items: response.items,
    nextCursor: response.nextCursor,
    currentCursor,
    requestedCursor: null,
    limit: response.limit,
    refresh: "idle",
  };
}

export function beginProductBrowserRequest(current: ProductBrowserState, requestedCursor: string | null): ProductBrowserState {
  if (current.kind === "ready" || current.kind === "empty") {
    return { ...current, requestedCursor, refresh: "refreshing" };
  }
  return current.kind === "permission_denied" ? current : { kind: "initial_loading", tenantId: current.tenantId };
}

export function failProductBrowserRequest(current: ProductBrowserState, message: string): ProductBrowserState {
  if (current.kind === "ready" || current.kind === "empty") {
    return { ...current, refresh: "failed", refreshMessage: message };
  }
  if (current.kind === "permission_denied") return current;
  return { kind: "blocking_error", tenantId: current.tenantId, message };
}

export function productErrorToIntent(
  error: unknown,
):
  | { readonly kind: "redirect_to_sign_in" }
  | { readonly kind: "show_permission_denied" }
  | { readonly kind: "show_not_found" }
  | { readonly kind: "show_error"; readonly message: string } {
  if (error instanceof ApiClientError && error.kind === "unauthenticated") return { kind: "redirect_to_sign_in" };
  if (error instanceof ApiClientError && error.kind === "forbidden") return { kind: "show_permission_denied" };
  if (error instanceof ApiClientError && error.kind === "not_found") return { kind: "show_not_found" };
  if (error instanceof ApiClientError && error.kind === "validation") return { kind: "show_error", message: "The product page link is no longer valid." };
  return { kind: "show_error", message: "Supplier products could not be loaded." };
}
