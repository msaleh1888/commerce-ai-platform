export type ProductListItem = {
  readonly id: string;
  readonly title: string;
  readonly supplierSku: string;
  readonly catalogSourceId: string;
  readonly catalogSourceDisplayName: string | null;
  readonly lifecycleStatus: "active" | "inactive" | "unknown";
  readonly brand: string | null;
  readonly category: string | null;
  readonly price: string;
  readonly currency: string;
  readonly importId: string;
  readonly sourceRowNumber: number;
  readonly updatedAt: string;
};

export type ProductListResponse = {
  readonly items: readonly ProductListItem[];
  readonly nextCursor: string | null;
  readonly limit: number;
};

export type ProductDetailResponse = ProductListItem & {
  readonly gtin: string | null;
  readonly manufacturerPartNumber: string | null;
  readonly rawSource: Record<string, string>;
  readonly provenance: Record<string, string | number>;
  readonly source: { readonly importId: string; readonly rowNumber: number };
  readonly createdAt: string;
};

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isNullableString(value: unknown): value is string | null {
  return typeof value === "string" || value === null;
}

function isStringRecord(value: unknown): value is Record<string, string> {
  return isRecord(value) && Object.values(value).every((item) => typeof item === "string");
}

function isProvenanceRecord(value: unknown): value is Record<string, string | number> {
  return isRecord(value) && Object.values(value).every((item) => typeof item === "string" || typeof item === "number");
}

function decodeListItem(value: unknown): ProductListItem {
  if (!isRecord(value)) throw new Error("Invalid product item.");
  if (
    typeof value.id !== "string" ||
    typeof value.title !== "string" ||
    typeof value.supplierSku !== "string" ||
    typeof value.catalogSourceId !== "string" ||
    !isNullableString(value.catalogSourceDisplayName) ||
    !["active", "inactive", "unknown"].includes(String(value.lifecycleStatus)) ||
    !isNullableString(value.brand) ||
    !isNullableString(value.category) ||
    typeof value.price !== "string" ||
    typeof value.currency !== "string" ||
    typeof value.importId !== "string" ||
    typeof value.sourceRowNumber !== "number" ||
    typeof value.updatedAt !== "string"
  ) {
    throw new Error("Invalid product item.");
  }
  return value as ProductListItem;
}

export function decodeProductListResponse(value: unknown): ProductListResponse {
  if (!isRecord(value) || !Array.isArray(value.items)) throw new Error("Invalid product list response.");
  if (!(typeof value.nextCursor === "string" || value.nextCursor === null) || typeof value.limit !== "number") {
    throw new Error("Invalid product list response.");
  }
  return {
    items: value.items.map(decodeListItem),
    nextCursor: value.nextCursor,
    limit: value.limit,
  };
}

export function decodeProductDetailResponse(value: unknown): ProductDetailResponse {
  const item = decodeListItem(value);
  if (!isRecord(value) || !isRecord(value.source)) throw new Error("Invalid product detail response.");
  if (
    !isNullableString(value.gtin) ||
    !isNullableString(value.manufacturerPartNumber) ||
    !isStringRecord(value.rawSource) ||
    !isProvenanceRecord(value.provenance) ||
    value.source.importId !== item.importId ||
    value.source.rowNumber !== item.sourceRowNumber ||
    typeof value.createdAt !== "string"
  ) {
    throw new Error("Invalid product detail response.");
  }
  return value as ProductDetailResponse;
}
