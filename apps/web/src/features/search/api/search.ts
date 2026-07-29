import { requestJson } from "@/lib/api-client";

import {
  decodeFilterOptionsResponse,
  decodeSearchResponse,
  type SearchFilterOptionsResponse,
  type SearchResponse,
} from "../schemas/view-model";
import type { SearchFilters } from "../state/search-state";

export function searchProducts(options: {
  readonly query: string;
  readonly filters?: SearchFilters;
  readonly cursor?: string | null;
  readonly limit?: number;
  readonly signal?: AbortSignal;
}): Promise<SearchResponse> {
  const params = new URLSearchParams();
  params.set("q", options.query);
  for (const category of options.filters?.category ?? []) params.append("category", category);
  for (const brand of options.filters?.brand ?? []) params.append("brand", brand);
  if (options.filters?.currency) params.set("currency", options.filters.currency);
  if (options.filters?.minPrice) params.set("minPrice", options.filters.minPrice);
  if (options.filters?.maxPrice) params.set("maxPrice", options.filters.maxPrice);
  for (const status of options.filters?.lifecycleStatuses ?? ["active", "unknown"]) params.append("lifecycleStatus", status);
  if (options.cursor) params.set("cursor", options.cursor);
  if (options.limit !== undefined) params.set("limit", String(options.limit));
  return requestJson(`/search/products?${params.toString()}`, { signal: options.signal }, decodeSearchResponse);
}

export function searchFilterOptions(options: {
  readonly field: "brand" | "category" | "currency";
  readonly q?: string;
  readonly limit?: number;
  readonly signal?: AbortSignal;
}): Promise<SearchFilterOptionsResponse> {
  const params = new URLSearchParams();
  params.set("field", options.field);
  if (options.q) params.set("q", options.q);
  if (options.limit !== undefined) params.set("limit", String(options.limit));
  return requestJson(`/search/filter-options?${params.toString()}`, { signal: options.signal }, decodeFilterOptionsResponse);
}
