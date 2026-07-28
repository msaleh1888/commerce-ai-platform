import type { ProductDetailResponse } from "../schemas/view-model";

export type ProductDetailState =
  | { readonly kind: "initial_loading"; readonly tenantId: string; readonly productId: string }
  | { readonly kind: "permission_denied"; readonly tenantId: string; readonly message: string }
  | { readonly kind: "not_found"; readonly tenantId: string; readonly message: string }
  | { readonly kind: "blocking_error"; readonly tenantId: string; readonly productId: string; readonly message: string }
  | {
      readonly kind: "ready";
      readonly tenantId: string;
      readonly detail: ProductDetailResponse;
      readonly refresh: "idle" | "refreshing" | "failed";
      readonly refreshMessage?: string;
    };

export function productDetailInitialState(
  allowedCapabilities: readonly string[],
  tenantId: string,
  productId: string,
  previous?: ProductDetailState,
): ProductDetailState {
  if (!allowedCapabilities.includes("catalog.product:read")) {
    return {
      kind: "permission_denied",
      tenantId,
      message: "catalog.product:read is required to inspect supplier products.",
    };
  }
  if (previous && previous.tenantId !== tenantId) {
    return { kind: "initial_loading", tenantId, productId };
  }
  return { kind: "initial_loading", tenantId, productId };
}

export function toProductDetailReadyState(detail: ProductDetailResponse, tenantId: string): ProductDetailState {
  return { kind: "ready", tenantId, detail, refresh: "idle" };
}

export function beginProductDetailRefresh(current: ProductDetailState): ProductDetailState {
  if (current.kind === "ready") return { ...current, refresh: "refreshing" };
  return current;
}

export function failProductDetailRequest(
  current: ProductDetailState,
  message: string,
  kind: "not_found" | "error" = "error",
): ProductDetailState {
  if (current.kind === "ready") return { ...current, refresh: "failed", refreshMessage: message };
  if (current.kind === "permission_denied") return current;
  if (kind === "not_found") return { kind: "not_found", tenantId: current.tenantId, message };
  const productId = current.kind === "blocking_error" || current.kind === "initial_loading" ? current.productId : "";
  return { kind: "blocking_error", tenantId: current.tenantId, productId, message };
}
