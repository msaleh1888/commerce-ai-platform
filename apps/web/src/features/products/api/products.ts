import { requestJson } from "@/lib/api-client";

import {
  decodeProductDetailResponse,
  decodeProductListResponse,
  type ProductDetailResponse,
  type ProductListResponse,
} from "../schemas/view-model";

export function browseProducts(options: {
  readonly cursor?: string | null;
  readonly lifecycleStatuses?: readonly ProductListResponse["items"][number]["lifecycleStatus"][];
  readonly limit?: number;
  readonly signal?: AbortSignal;
}): Promise<ProductListResponse> {
  const params = new URLSearchParams();
  if (options.cursor) params.set("cursor", options.cursor);
  for (const status of options.lifecycleStatuses ?? ["active", "unknown"]) params.append("lifecycleStatus", status);
  if (options.limit !== undefined) params.set("limit", String(options.limit));
  const query = params.toString();
  return requestJson(`/products${query ? `?${query}` : ""}`, { signal: options.signal }, decodeProductListResponse);
}

export function loadProductDetail(options: {
  readonly productId: string;
  readonly signal?: AbortSignal;
}): Promise<ProductDetailResponse> {
  return requestJson(`/products/${encodeURIComponent(options.productId)}`, { signal: options.signal }, decodeProductDetailResponse);
}
