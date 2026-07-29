import assert from "node:assert/strict";
import test from "node:test";

import { ApiClientError } from "@/lib/api-client";

import { loadImportDetail, uploadSupplierCatalog } from "../api/imports";


const validDetail = {
  auditHistory: [],
  counts: { accepted: 0, rejected: 0 },
  id: "import_1",
  productsPage: {
    items: [{
      brand: null,
      catalogSourceDisplayName: "Northstar Main Feed",
      catalogSourceId: "catalog_source_main",
      category: null,
      currency: "USD",
      gtin: null,
      id: "supplier_product_1",
      lifecycleStatus: "active",
      manufacturerPartNumber: null,
      price: "89.99",
      provenance: { sourceRowNumber: 1 },
      rawSource: { supplier_sku: "SKU-1" },
      sourceRowNumber: 1,
      supplierSku: "SKU-1",
      title: "Trail Shoe",
    }],
    limit: 50,
    nextAfterRow: null,
  },
  rowFailures: [{ evidenceReference: "row:3:availability_status", reasonCode: "unsupported_availability_status", sourceRowNumber: 3 }],
  source: {
    byteSize: 10,
    contentType: "text/csv",
    filename: "catalog.csv",
    sha256: "a".repeat(64),
  },
  status: "queued",
  tenantId: "tenant_northstar",
};

test("import detail validates the response and forwards abort signals", async () => {
  const controller = new AbortController();
  let receivedSignal: AbortSignal | null = null;
  globalThis.fetch = async (_input, init) => {
    receivedSignal = init?.signal ?? null;
    return Response.json(validDetail);
  };

  const detail = await loadImportDetail("import_1", { signal: controller.signal });

  assert.equal(detail.id, "import_1");
  assert.equal(detail.productsPage.items[0].catalogSourceDisplayName, "Northstar Main Feed");
  assert.equal(detail.rowFailures[0].reasonCode, "unsupported_availability_status");
  assert.equal(receivedSignal, controller.signal);
});

for (const [status, kind] of [
  [401, "unauthenticated"],
  [403, "forbidden"],
  [404, "not_found"],
  [422, "validation"],
  [503, "server"],
] as const) {
  test(`import detail maps ${status} to ${kind}`, async () => {
    globalThis.fetch = async () => Response.json({ code: "safe_error" }, { status });

    await assert.rejects(
      loadImportDetail("import_1"),
      (error: unknown) => error instanceof ApiClientError && error.kind === kind && error.status === status,
    );
  });
}

test("import detail rejects an invalid success payload", async () => {
  globalThis.fetch = async () => Response.json({ id: "import_1" });

  await assert.rejects(
    loadImportDetail("import_1"),
    (error: unknown) => error instanceof ApiClientError && error.kind === "invalid_response",
  );
});

test("CSV uploads normalize a browser MIME alias to text/csv", async () => {
  globalThis.fetch = async (_input, init) => {
    const body = init?.body;
    assert.ok(body instanceof FormData);
    const file = body.get("file");
    assert.ok(file instanceof File);
    assert.equal(body.get("catalogSourceId"), "catalog_source_main");
    assert.equal(file.name, "supplier.csv");
    assert.equal(file.type, "text/csv");
    return Response.json({ id: "import_1", tenantId: "tenant_northstar", status: "queued" });
  };

  await uploadSupplierCatalog(
    new File(["supplier_sku,title,price,currency\\nSKU-1,Trail Shoe,89.99,USD\\n"], "supplier.csv", {
      type: "application/vnd.ms-excel",
    }),
    "catalog_source_main",
  );
});

test("catalog upload preserves the API safe validation message", async () => {
  globalThis.fetch = async () =>
    Response.json(
      { code: "unsupported_import_media_type", message: "Catalog imports accept CSV or JSON files only." },
      { status: 415 },
    );

  await assert.rejects(
    uploadSupplierCatalog(new File(["not a catalog"], "products.txt", { type: "text/plain" }), "catalog_source_main"),
    (error: unknown) =>
      error instanceof ApiClientError &&
      error.kind === "validation" &&
      error.message === "Catalog imports accept CSV or JSON files only.",
  );
});

test("catalog upload returns the existing import for a duplicate-content conflict", async () => {
  globalThis.fetch = async () =>
    Response.json(
      {
        code: "duplicate_import_content",
        importId: "import_existing",
        message: "This catalog was already imported. Showing the existing import.",
        status: "completed",
      },
      { status: 409 },
    );

  const result = await uploadSupplierCatalog(
    new File(["supplier_sku,title,price,currency\\nSKU-1,Trail Shoe,89.99,USD\\n"], "supplier.csv", {
      type: "text/csv",
    }),
    "catalog_source_main",
  );

  assert.deepEqual(result, {
    id: "import_existing",
    kind: "duplicate",
    message: "This catalog was already imported. Showing the existing import.",
    status: "completed",
  });
});

test("import detail distinguishes network failure and abort", async () => {
  globalThis.fetch = async () => {
    throw new TypeError("connection refused");
  };
  await assert.rejects(
    loadImportDetail("import_1"),
    (error: unknown) => error instanceof ApiClientError && error.kind === "network",
  );

  globalThis.fetch = async () => {
    throw new DOMException("aborted", "AbortError");
  };
  await assert.rejects(
    loadImportDetail("import_1"),
    (error: unknown) => error instanceof ApiClientError && error.kind === "aborted",
  );
});
