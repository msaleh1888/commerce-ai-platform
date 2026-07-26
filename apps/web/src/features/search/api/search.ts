import { requestJson } from "@/lib/api-client";

import { decodeSearchResponse, type SearchResponse } from "../schemas/view-model";

export function searchProducts(options: {
  readonly query: string;
  readonly cursor?: string | null;
  readonly limit?: number;
  readonly signal?: AbortSignal;
}): Promise<SearchResponse> {
  const params = new URLSearchParams();
  params.set("q", options.query);
  if (options.cursor) params.set("cursor", options.cursor);
  if (options.limit !== undefined) params.set("limit", String(options.limit));
  return requestJson(`/search/products?${params.toString()}`, { signal: options.signal }, decodeSearchResponse);
}
