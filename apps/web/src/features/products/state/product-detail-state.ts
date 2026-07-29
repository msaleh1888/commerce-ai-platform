import type { ProductDetailResponse } from "../schemas/view-model";
import { DEFAULT_PRODUCT_LIFECYCLE_STATUSES, type ProductBrowserRoute } from "./product-browser-route";

export type ProductDetailState =
  | { readonly kind: "initial_loading"; readonly tenantId: string; readonly productId: string; readonly returnRoute: ProductBrowserRoute }
  | { readonly kind: "permission_denied"; readonly tenantId: string; readonly message: string }
  | { readonly kind: "not_found"; readonly tenantId: string; readonly message: string; readonly returnRoute: ProductBrowserRoute }
  | { readonly kind: "blocking_error"; readonly tenantId: string; readonly productId: string; readonly message: string; readonly returnRoute: ProductBrowserRoute }
  | {
      readonly kind: "ready";
      readonly tenantId: string;
      readonly detail: ProductDetailResponse;
      readonly returnRoute: ProductBrowserRoute;
      readonly refresh: "idle" | "refreshing" | "failed";
      readonly refreshMessage?: string;
    };

export function productDetailInitialState(
  allowedCapabilities: readonly string[],
  tenantId: string,
  productId: string,
  previous?: ProductDetailState,
  returnRoute: ProductBrowserRoute = { cursor: null, lifecycleStatuses: DEFAULT_PRODUCT_LIFECYCLE_STATUSES, limit: 50 },
): ProductDetailState {
  if (!allowedCapabilities.includes("catalog.product:read")) {
    return {
      kind: "permission_denied",
      tenantId,
      message: "catalog.product:read is required to inspect supplier products.",
    };
  }
  if (previous && previous.tenantId !== tenantId) {
    return { kind: "initial_loading", tenantId, productId, returnRoute };
  }
  return { kind: "initial_loading", tenantId, productId, returnRoute };
}

export function toProductDetailReadyState(
  detail: ProductDetailResponse,
  tenantId: string,
  returnRoute: ProductBrowserRoute = { cursor: null, lifecycleStatuses: DEFAULT_PRODUCT_LIFECYCLE_STATUSES, limit: 50 },
): ProductDetailState {
  return { kind: "ready", tenantId, detail, returnRoute, refresh: "idle" };
}

export function beginProductDetailRefresh(current: ProductDetailState): ProductDetailState {
  if (current.kind === "ready") return { ...current, refresh: "refreshing" };
  if (current.kind === "blocking_error") {
    return { kind: "initial_loading", tenantId: current.tenantId, productId: current.productId, returnRoute: current.returnRoute };
  }
  return current;
}

export function failProductDetailRequest(
  current: ProductDetailState,
  message: string,
  kind: "not_found" | "error" = "error",
): ProductDetailState {
  if (current.kind === "ready") return { ...current, refresh: "failed", refreshMessage: message };
  if (current.kind === "permission_denied") return current;
  const returnRoute =
    current.kind === "initial_loading" || current.kind === "blocking_error" || current.kind === "not_found"
      ? current.returnRoute
      : { cursor: null, lifecycleStatuses: DEFAULT_PRODUCT_LIFECYCLE_STATUSES, limit: 50 };
  if (kind === "not_found") return { kind: "not_found", tenantId: current.tenantId, message, returnRoute };
  const productId = current.kind === "blocking_error" || current.kind === "initial_loading" ? current.productId : "";
  return { kind: "blocking_error", tenantId: current.tenantId, productId, message, returnRoute };
}
