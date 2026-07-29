import { ApiClientError, requestJson } from "@/lib/api-client";

import { decodeCatalogSources, decodeImportDetail, type CatalogSource, type ImportDetail } from "../schemas/view-model";

export type CatalogUploadResult =
  | { readonly id: string; readonly kind: "created"; readonly status: string; readonly tenantId: string }
  | { readonly id: string; readonly kind: "duplicate"; readonly message: string; readonly status: ImportDetail["status"] };

export async function listCatalogSources(options: { readonly signal?: AbortSignal } = {}): Promise<readonly CatalogSource[]> {
  return requestJson("/imports/sources", { signal: options.signal }, decodeCatalogSources);
}

export async function createCatalogSource(displayName: string): Promise<CatalogSource> {
  return requestJson(
    "/imports/sources",
    {
      body: JSON.stringify({ displayName, operationId: `source_${crypto.randomUUID()}` }),
      headers: { "Content-Type": "application/json" },
      method: "POST",
    },
    (value) => decodeCatalogSources({ items: [value] })[0],
  );
}

export async function uploadSupplierCatalog(file: File, catalogSourceId: string): Promise<CatalogUploadResult> {
  const body = new FormData();
  body.append("catalogSourceId", catalogSourceId);
  body.append("file", normalizeCatalogUploadFile(file));
  try {
    const created = await requestJson("/imports", {
      body,
      method: "POST",
    }, decodeCreatedImport);
    return { ...created, kind: "created" };
  } catch (error) {
    if (error instanceof ApiClientError && error.kind === "conflict") {
      return decodeDuplicateImport(error);
    }
    throw error;
  }
}

function normalizeCatalogUploadFile(file: File): File {
  const filename = file.name.toLowerCase();
  const browserCsvTypes = new Set(["", "text/csv", "text/plain", "application/vnd.ms-excel"]);
  if (filename.endsWith(".csv") && browserCsvTypes.has(file.type.toLowerCase())) {
    return new File([file], file.name, { lastModified: file.lastModified, type: "text/csv" });
  }
  return file;
}

export async function loadImportDetail(
  importId: string,
  options: { readonly afterRow?: number; readonly limit?: number; readonly signal?: AbortSignal } = {},
): Promise<ImportDetail> {
  const query = new URLSearchParams();
  if (options.afterRow !== undefined) query.set("afterRow", String(options.afterRow));
  if (options.limit !== undefined) query.set("limit", String(options.limit));
  const suffix = query.size > 0 ? `?${query.toString()}` : "";
  return requestJson(`/imports/${encodeURIComponent(importId)}${suffix}`, { signal: options.signal }, decodeImportDetail);
}

function decodeCreatedImport(value: unknown): { id: string; tenantId: string; status: string } {
  if (
    typeof value !== "object" ||
    value === null ||
    !("id" in value) ||
    !("tenantId" in value) ||
    !("status" in value) ||
    typeof value.id !== "string" ||
    typeof value.tenantId !== "string" ||
    typeof value.status !== "string"
  ) {
    throw new Error("Invalid import creation response.");
  }
  return { id: value.id, tenantId: value.tenantId, status: value.status };
}

function decodeDuplicateImport(error: ApiClientError): CatalogUploadResult {
  const body = error.body;
  const statuses: readonly ImportDetail["status"][] = ["queued", "processing", "completed", "failed", "partial"];
  if (
    body === null ||
    body.code !== "duplicate_import_content" ||
    typeof body.importId !== "string" ||
    typeof body.message !== "string" ||
    typeof body.status !== "string" ||
    !statuses.includes(body.status as ImportDetail["status"])
  ) {
    throw new ApiClientError("The API returned an invalid duplicate import response.", "invalid_response", error.status);
  }
  return {
    id: body.importId,
    kind: "duplicate",
    message: body.message,
    status: body.status as ImportDetail["status"],
  };
}
