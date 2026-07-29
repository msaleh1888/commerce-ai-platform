export type SearchResultItem = {
  readonly productId: string;
  readonly position: number;
  readonly title: string;
  readonly supplierSku: string;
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
