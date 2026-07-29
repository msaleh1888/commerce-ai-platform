export type SearchResultItem = {
  readonly productId: string;
  readonly position: number;
  readonly title: string;
  readonly supplierSku: string;
  readonly catalogSourceId: string;
  readonly catalogSourceDisplayName: string | null;
  readonly lifecycleStatus: "active" | "inactive" | "unknown";
  readonly brand: string | null;
  readonly category: string | null;
  readonly price: string;
  readonly currency: string;
  readonly score: number;
  readonly matchedFields: readonly string[];
  readonly importId: string;
  readonly sourceRowNumber: number;
};

export type SearchResponse = {
  readonly query: { readonly submitted: string; readonly normalized: string };
  readonly mode: "lexical";
  readonly configuration: { readonly id: "lexical_postgres_fts_v1"; readonly version: string };
  readonly items: readonly SearchResultItem[];
  readonly nextCursor: string | null;
  readonly limit: number;
};

export type SearchFilterOption = {
  readonly field: "brand" | "category" | "currency";
  readonly displayValue: string;
  readonly normalizedKey: string;
};

export type SearchFilterOptionsResponse = {
  readonly field: "brand" | "category" | "currency";
  readonly items: readonly SearchFilterOption[];
};

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isNullableString(value: unknown): value is string | null {
  return typeof value === "string" || value === null;
}

function decodeItem(value: unknown): SearchResultItem {
  if (!isRecord(value) || !Array.isArray(value.matchedFields)) {
    throw new Error("Invalid search result item.");
  }
  if (
    typeof value.productId !== "string" ||
    typeof value.position !== "number" ||
    typeof value.title !== "string" ||
    typeof value.supplierSku !== "string" ||
    typeof value.catalogSourceId !== "string" ||
    !isNullableString(value.catalogSourceDisplayName) ||
    !["active", "inactive", "unknown"].includes(String(value.lifecycleStatus)) ||
    !isNullableString(value.brand) ||
    !isNullableString(value.category) ||
    typeof value.price !== "string" ||
    typeof value.currency !== "string" ||
    typeof value.score !== "number" ||
    !value.matchedFields.every((field) => typeof field === "string") ||
    typeof value.importId !== "string" ||
    typeof value.sourceRowNumber !== "number"
  ) {
    throw new Error("Invalid search result item.");
  }
  return value as SearchResultItem;
}

function isFilterField(value: unknown): value is SearchFilterOption["field"] {
  return value === "brand" || value === "category" || value === "currency";
}

function decodeFilterOption(value: unknown): SearchFilterOption {
  if (
    !isRecord(value) ||
    !isFilterField(value.field) ||
    typeof value.displayValue !== "string" ||
    typeof value.normalizedKey !== "string"
  ) {
    throw new Error("Invalid search filter option.");
  }
  return value as SearchFilterOption;
}

export function decodeFilterOptionsResponse(value: unknown): SearchFilterOptionsResponse {
  if (!isRecord(value) || !isFilterField(value.field) || !Array.isArray(value.items)) {
    throw new Error("Invalid search filter options response.");
  }
  return {
    field: value.field,
    items: value.items.map(decodeFilterOption),
  };
}

export function decodeSearchResponse(value: unknown): SearchResponse {
  if (!isRecord(value) || !isRecord(value.query) || !isRecord(value.configuration) || !Array.isArray(value.items)) {
    throw new Error("Invalid search response.");
  }
  if (
    typeof value.query.submitted !== "string" ||
    typeof value.query.normalized !== "string" ||
    value.mode !== "lexical" ||
    value.configuration.id !== "lexical_postgres_fts_v1" ||
    typeof value.configuration.version !== "string" ||
    !(typeof value.nextCursor === "string" || value.nextCursor === null) ||
    typeof value.limit !== "number"
  ) {
    throw new Error("Invalid search response.");
  }
  return {
    query: value.query as SearchResponse["query"],
    mode: "lexical",
    configuration: value.configuration as SearchResponse["configuration"],
    items: value.items.map(decodeItem),
    nextCursor: value.nextCursor,
    limit: value.limit,
  };
}
