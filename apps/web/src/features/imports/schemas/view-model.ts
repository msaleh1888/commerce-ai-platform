export type ImportProduct = {
  readonly id: string;
  readonly sourceRowNumber: number;
  readonly supplierSku: string;
  readonly title: string;
  readonly brand: string | null;
  readonly category: string | null;
  readonly price: string;
  readonly currency: string;
  readonly gtin: string | null;
  readonly manufacturerPartNumber: string | null;
  readonly rawSource: Record<string, string>;
  readonly provenance: Record<string, string | number>;
};

export type ImportAuditEvent = {
  readonly eventType: string;
  readonly fromStatus: string | null;
  readonly toStatus: string;
  readonly message: string;
  readonly createdAt: string;
};

export type ImportDetail = {
  readonly id: string;
  readonly tenantId: string;
  readonly status: "queued" | "processing" | "completed" | "failed" | "partial";
  readonly source: {
    readonly filename: string;
    readonly contentType: string;
    readonly sha256: string;
    readonly byteSize: number;
  };
  readonly counts: { readonly accepted: number; readonly rejected: number };
  readonly productsPage: {
    readonly items: readonly ImportProduct[];
    readonly nextAfterRow: number | null;
    readonly limit: number;
  };
  readonly auditHistory: readonly ImportAuditEvent[];
};

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isNullableString(value: unknown): value is string | null {
  return typeof value === "string" || value === null;
}

function decodeProduct(value: unknown): ImportProduct {
  if (!isRecord(value)) throw new Error("Invalid import product.");
  if (
    typeof value.id !== "string" ||
    typeof value.sourceRowNumber !== "number" ||
    typeof value.supplierSku !== "string" ||
    typeof value.title !== "string" ||
    !isNullableString(value.brand) ||
    !isNullableString(value.category) ||
    typeof value.price !== "string" ||
    typeof value.currency !== "string" ||
    !isNullableString(value.gtin) ||
    !isNullableString(value.manufacturerPartNumber) ||
    !isRecord(value.rawSource) ||
    !isRecord(value.provenance)
  ) {
    throw new Error("Invalid import product.");
  }
  return value as ImportProduct;
}

export function decodeImportDetail(value: unknown): ImportDetail {
  if (!isRecord(value) || !isRecord(value.source) || !isRecord(value.counts) || !isRecord(value.productsPage)) {
    throw new Error("Invalid import detail.");
  }
  const statuses: readonly ImportDetail["status"][] = ["queued", "processing", "completed", "failed", "partial"];
  if (
    typeof value.id !== "string" ||
    typeof value.tenantId !== "string" ||
    typeof value.status !== "string" ||
    !statuses.includes(value.status as ImportDetail["status"]) ||
    typeof value.source.filename !== "string" ||
    typeof value.source.contentType !== "string" ||
    typeof value.source.sha256 !== "string" ||
    typeof value.source.byteSize !== "number" ||
    typeof value.counts.accepted !== "number" ||
    typeof value.counts.rejected !== "number" ||
    !Array.isArray(value.productsPage.items) ||
    typeof value.productsPage.limit !== "number" ||
    !(typeof value.productsPage.nextAfterRow === "number" || value.productsPage.nextAfterRow === null) ||
    !Array.isArray(value.auditHistory)
  ) {
    throw new Error("Invalid import detail.");
  }
  const auditHistory = value.auditHistory.map((event) => {
    if (
      !isRecord(event) ||
      typeof event.eventType !== "string" ||
      !isNullableString(event.fromStatus) ||
      typeof event.toStatus !== "string" ||
      typeof event.message !== "string" ||
      typeof event.createdAt !== "string"
    ) {
      throw new Error("Invalid import audit event.");
    }
    return event as ImportAuditEvent;
  });
  return {
    id: value.id,
    tenantId: value.tenantId,
    status: value.status as ImportDetail["status"],
    source: value.source as ImportDetail["source"],
    counts: value.counts as ImportDetail["counts"],
    productsPage: {
      items: value.productsPage.items.map(decodeProduct),
      nextAfterRow: value.productsPage.nextAfterRow as number | null,
      limit: value.productsPage.limit,
    },
    auditHistory,
  };
}

export type ImportFeatureState =
  | { readonly kind: "loading"; readonly message: string }
  | { readonly kind: "empty"; readonly message: string }
  | { readonly kind: "error"; readonly message: string }
  | { readonly kind: "permission_denied"; readonly message: string }
  | {
      readonly kind: "ready";
      readonly detail: ImportDetail;
      readonly refresh: "idle" | "refreshing" | "failed";
      readonly refreshMessage?: string;
    };

export function toImportFeatureState(
  detail: ImportDetail | null,
  allowedCapabilities: readonly string[],
): ImportFeatureState {
  if (!allowedCapabilities.includes("catalog.import:read")) {
    return {
      kind: "permission_denied",
      message: "catalog.import:read is required to inspect catalog imports.",
    };
  }
  if (detail === null) {
    return { kind: "empty", message: "No supplier import has been selected." };
  }
  return { kind: "ready", detail, refresh: "idle" };
}

export function beginImportRefresh(
  current: ImportFeatureState,
  allowedCapabilities: readonly string[],
): ImportFeatureState {
  if (!allowedCapabilities.includes("catalog.import:read")) {
    return toImportFeatureState(null, allowedCapabilities);
  }
  if (current.kind === "ready") {
    return { kind: "ready", detail: current.detail, refresh: "refreshing" };
  }
  return { kind: "loading", message: "Loading import status." };
}

export function failImportRefresh(current: ImportFeatureState, message: string): ImportFeatureState {
  if (current.kind === "ready") {
    return { kind: "ready", detail: current.detail, refresh: "failed", refreshMessage: message };
  }
  return { kind: "error", message };
}

export function shouldRefreshImportStatus(status: ImportDetail["status"]): boolean {
  return status === "queued" || status === "processing";
}
