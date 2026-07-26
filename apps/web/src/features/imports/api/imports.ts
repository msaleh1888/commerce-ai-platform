import { requestJson } from "@/lib/api-client";

import { decodeImportDetail, type ImportDetail } from "../schemas/view-model";

export async function uploadSupplierCatalog(file: File): Promise<{ id: string; tenantId: string; status: string }> {
  const body = new FormData();
  body.append("file", normalizeCatalogUploadFile(file));
  return requestJson("/imports", {
    body,
    method: "POST",
  }, decodeCreatedImport);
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
