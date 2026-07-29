import assert from "node:assert/strict";
import test from "node:test";
import React, { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

import { ApiClientError } from "@/lib/api-client";

import { ProductDetailStateView } from "../components/ProductDetailWorkspace";
import { ProductBrowserStateView } from "../components/ProductBrowserWorkspace";
import { parseProductBrowserRoute, productBrowserRouteHref, productDetailHref, sameProductBrowserRoute } from "../state/product-browser-route";
import { decodeProductDetailResponse, decodeProductListResponse, type ProductDetailResponse } from "../schemas/view-model";
import {
  beginProductBrowserRequest,
  failProductBrowserRequest,
  productErrorToIntent,
  productsIdleState,
  toProductBrowserReadyState,
  type ProductBrowserTransition,
} from "../state/product-browser-state";
import {
  beginProductDetailRefresh,
  failProductDetailRequest,
  productDetailInitialState,
  toProductDetailReadyState,
} from "../state/product-detail-state";

globalThis.React = React;

const listPayload = {
  items: [{
    id: "supplier_product_1",
    title: "Trail Shoe",
    supplierSku: "SKU-1",
    catalogSourceId: "catalog_source_main",
    catalogSourceDisplayName: "Northstar Main Feed",
    lifecycleStatus: "active" as const,
    brand: "Northstar",
    category: "Footwear",
    price: "89.99",
    currency: "USD",
    importId: "import_1",
    sourceRowNumber: 7,
    updatedAt: "2026-07-26T12:00:00Z",
  }],
  nextCursor: "cursor_1",
  limit: 50,
};

const detailPayload: ProductDetailResponse = {
  ...listPayload.items[0],
  gtin: "0001112223334",
  manufacturerPartNumber: "MPN-1",
  rawSource: { supplier_sku: "SKU-1", title: "Trail Shoe" },
  provenance: { importId: "import_1", mappingVersion: "m3_supplier_v1", sourceRowNumber: 7 },
  source: { importId: "import_1", rowNumber: 7 },
  createdAt: "2026-07-26T11:59:00Z",
};

test("product decoders and browser state cover ready, empty, denied, loading, and blocking error", () => {
  const decoded = decodeProductListResponse(listPayload);
  assert.equal(decoded.items[0].id, "supplier_product_1");
  assert.equal(decodeProductDetailResponse(detailPayload).rawSource.title, "Trail Shoe");

  assert.equal(productsIdleState([], "tenant_northstar").kind, "permission_denied");
  assert.equal(productsIdleState(["catalog.product:read"], "tenant_northstar").kind, "initial_loading");
  assert.equal(toProductBrowserReadyState({ ...decoded, items: [] }, "tenant_northstar", null).kind, "empty");
  assert.equal(toProductBrowserReadyState(decoded, "tenant_northstar", null).kind, "ready");
  assert.equal(failProductBrowserRequest({ kind: "initial_loading", tenantId: "tenant_northstar" }, "Failed.").kind, "blocking_error");
});

test("next-page refresh failure preserves prior product table and tenant reset clears it", () => {
  const ready = toProductBrowserReadyState(decodeProductListResponse(listPayload), "tenant_northstar", null);
  const transition: ProductBrowserTransition = {
    direction: "next",
    priorRoute: { cursor: null, lifecycleStatuses: ["active", "unknown"], limit: 50 },
    targetRoute: { cursor: "cursor_1", lifecycleStatuses: ["active", "unknown"], limit: 50 },
  };
  const refreshing = beginProductBrowserRequest(ready, transition);
  const failed = failProductBrowserRequest(refreshing, "Next page failed.");

  assert.equal(refreshing.kind, "ready");
  assert.equal(refreshing.refresh, "refreshing");
  assert.deepEqual(refreshing.pendingTransition, transition);
  assert.equal(failed.kind, "ready");
  assert.equal(failed.kind === "ready" && failed.items.length, 1);
  assert.equal(failed.kind === "ready" && failed.refresh, "failed");
  assert.deepEqual(failed.kind === "ready" && failed.pendingTransition, transition);
  assert.equal(productsIdleState(["catalog.product:read"], "tenant_acme", failed).kind, "initial_loading");
});

test("browser UI renders source columns, retry controls, and no canonical or confidence wording", () => {
  const ready = toProductBrowserReadyState(decodeProductListResponse(listPayload), "tenant_northstar", null);
  const failed = failProductBrowserRequest(
    beginProductBrowserRequest(ready, {
      direction: "next",
      priorRoute: { cursor: null, lifecycleStatuses: ["active", "unknown"], limit: 50 },
      targetRoute: { cursor: "cursor_1", lifecycleStatuses: ["active", "unknown"], limit: 50 },
    }),
    "Page failed.",
  );
  const markup = renderToStaticMarkup(createElement(ProductBrowserStateView, { state: failed }));

  assert.match(markup, /Supplier products/);
  assert.match(markup, /Trail Shoe/);
  assert.match(markup, /SKU-1/);
  assert.match(markup, /Northstar Main Feed/);
  assert.match(markup, /import_1/);
  assert.match(markup, /row 7/);
  assert.match(markup, /Page failed/);
  assert.doesNotMatch(markup.toLowerCase(), /canonical|confidence/);
});

test("product browser route helper parses, serializes, and compares cursor and limit", () => {
  const requested = parseProductBrowserRoute(new URLSearchParams("cursor=cursor_2&limit=1"));
  const invalidLimit = parseProductBrowserRoute(new URLSearchParams("cursor=cursor_2&limit=oops"));
  const defaultRoute = parseProductBrowserRoute(new URLSearchParams(""));

  assert.deepEqual(requested, { cursor: "cursor_2", lifecycleStatuses: ["active", "unknown"], limit: 1 });
  assert.deepEqual(invalidLimit, { cursor: "cursor_2", lifecycleStatuses: ["active", "unknown"], limit: 50 });
  assert.equal(productBrowserRouteHref(requested), "/products?cursor=cursor_2&limit=1");
  assert.equal(productBrowserRouteHref(defaultRoute), "/products");
  assert.equal(sameProductBrowserRoute(requested, { cursor: "cursor_2", lifecycleStatuses: ["active", "unknown"], limit: 1 }), true);
  assert.equal(sameProductBrowserRoute(requested, defaultRoute), false);
});

test("product errors map to session redirect and permission outcomes", () => {
  assert.deepEqual(productErrorToIntent(new ApiClientError("expired", "unauthenticated", 401)), {
    kind: "redirect_to_sign_in",
  });
  assert.deepEqual(productErrorToIntent(new ApiClientError("denied", "forbidden", 403)), {
    kind: "show_permission_denied",
  });
});

test("detail state covers ready, not found, denied, initial error, and refresh failure preservation", () => {
  const detail = decodeProductDetailResponse(detailPayload);
  assert.equal(productDetailInitialState([], "tenant_northstar", "supplier_product_1").kind, "permission_denied");
  assert.equal(productDetailInitialState(["catalog.product:read"], "tenant_northstar", "supplier_product_1").kind, "initial_loading");
  assert.equal(toProductDetailReadyState(detail, "tenant_northstar").kind, "ready");
  const ready = toProductDetailReadyState(detail, "tenant_northstar");
  const refreshing = beginProductDetailRefresh(ready);
  const failed = failProductDetailRequest(refreshing, "Refresh failed.");
  assert.equal(failed.kind, "ready");
  assert.equal(failed.kind === "ready" && failed.detail.id, "supplier_product_1");
  assert.equal(failed.kind === "ready" && failed.refresh, "failed");
  assert.equal(
    failProductDetailRequest(
      { kind: "initial_loading", tenantId: "tenant_northstar", productId: "missing", returnRoute: { cursor: null, lifecycleStatuses: ["active", "unknown"], limit: 50 } },
      "Not found.",
      "not_found",
    ).kind,
    "not_found",
  );
  assert.equal(
    failProductDetailRequest(
      { kind: "initial_loading", tenantId: "tenant_northstar", productId: "supplier_product_1", returnRoute: { cursor: null, lifecycleStatuses: ["active", "unknown"], limit: 50 } },
      "Failed.",
    ).kind,
    "blocking_error",
  );
});

test("detail UI renders normalized fields, import provenance, original source values, and no raw JSON dump", () => {
  const ready = toProductDetailReadyState(decodeProductDetailResponse(detailPayload), "tenant_northstar");
  const failed = failProductDetailRequest(beginProductDetailRefresh(ready), "Refresh failed.");
  const markup = renderToStaticMarkup(createElement(ProductDetailStateView, { state: failed }));

  assert.match(markup, /Trail Shoe/);
  assert.match(markup, /Normalized fields/);
  assert.match(markup, /Import provenance/);
  assert.match(markup, /Northstar Main Feed/);
  assert.match(markup, /Original source values/);
  assert.match(markup, /m3_supplier_v1/);
  assert.match(markup, /supplier_sku/);
  assert.match(markup, /Refresh failed/);
  assert.doesNotMatch(markup, /{&quot;supplier_sku/);
  assert.doesNotMatch(markup.toLowerCase(), /canonical|confidence/);
});

test("detail initial failure renders retry and preserves the exact product browser return route", () => {
  const returnRoute = { cursor: "cursor_2", lifecycleStatuses: ["active", "unknown"] as const, limit: 1 };
  const loading = productDetailInitialState(["catalog.product:read"], "tenant_northstar", "supplier_product_1", undefined, returnRoute);
  const failed = failProductDetailRequest(loading, "Detail failed.");
  const markup = renderToStaticMarkup(
    createElement(ProductDetailStateView, {
      onRetry: () => undefined,
      productsHref: productBrowserRouteHref(returnRoute),
      state: failed,
    }),
  );

  assert.equal(productDetailHref("supplier_product_1", returnRoute), "/products/supplier_product_1?cursor=cursor_2&limit=1");
  assert.match(markup, /Retry/);
  assert.match(markup, /href="\/products\?cursor=cursor_2&amp;limit=1"/);
});

test("detail not-found state returns to the exact originating browser route", () => {
  const returnRoute = { cursor: "cursor_2", lifecycleStatuses: ["active", "unknown"] as const, limit: 1 };
  const missing = failProductDetailRequest(
    { kind: "initial_loading", tenantId: "tenant_northstar", productId: "missing", returnRoute },
    "This supplier product is not available in the active tenant.",
    "not_found",
  );
  const markup = renderToStaticMarkup(
    createElement(ProductDetailStateView, {
      productsHref: productBrowserRouteHref(returnRoute),
      state: missing,
    }),
  );

  assert.match(markup, /href="\/products\?cursor=cursor_2&amp;limit=1"/);
});
