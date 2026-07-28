import assert from "node:assert/strict";
import test from "node:test";
import React, { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

import { ApiClientError } from "@/lib/api-client";

import { SearchStateView } from "../components/SearchWorkspace";
import { decodeFilterOptionsResponse, decodeSearchResponse } from "../schemas/view-model";
import {
  addFilterValue,
  beginSearchRequest,
  clearFilters,
  applySearchFailure,
  failSearchRequest,
  removeFilterValue,
  restartSearchFromFirstPage,
  routeStateFromParams,
  routeStateIdentity,
  routeStateShouldLoad,
  searchErrorToIntent,
  searchIdleState,
  searchFiltersAreValid,
  serializeRouteState,
  toSearchReadyState,
  type SearchFeatureState,
} from "../state/search-state";

globalThis.React = React;

const apiPayload = {
  query: { submitted: "trail", normalized: "trail" },
  mode: "lexical",
  configuration: { id: "lexical_postgres_fts_v1", version: "2026-07-26" },
  items: [{
    productId: "supplier_product_1",
    position: 1,
    title: "Trail Shoe",
    supplierSku: "SKU-1",
    brand: "Northstar",
    category: "Footwear",
    price: "89.99",
    currency: "USD",
    score: 0.42,
    matchedFields: ["title", "supplierSku"],
    importId: "import_1",
    sourceRowNumber: 7,
  }],
  nextCursor: "cursor_1",
  limit: 20,
};

test("decoder and state cover idle, loading, ready, zero, denied, and blocking error", () => {
  const decoded = decodeSearchResponse(apiPayload);
  assert.equal(decoded.configuration.id, "lexical_postgres_fts_v1");
  assert.equal(decoded.items[0].matchedFields[0], "title");

  assert.deepEqual(searchIdleState(["catalog.product:read"], "tenant_northstar"), {
    kind: "idle",
    tenantId: "tenant_northstar",
  });
  assert.equal(searchIdleState([], "tenant_northstar").kind, "permission_denied");
  assert.equal(beginSearchRequest(searchIdleState(["catalog.product:read"], "tenant_northstar"), "trail", "initial").kind, "initial_loading");
  assert.equal(toSearchReadyState({ ...decoded, items: [] }).kind, "zero_results");
  assert.equal(toSearchReadyState(decoded).kind, "ready");
  assert.equal(failSearchRequest({ kind: "initial_loading", tenantId: "tenant_northstar", query: "trail" }, "Failed.").kind, "blocking_error");
});

test("changed-query and paging refresh preserve previous results on failure", () => {
  const ready = toSearchReadyState(decodeSearchResponse(apiPayload));
  const searching = beginSearchRequest(ready, "boots", "changed_query");
  assert.equal(searching.kind, "ready");
  assert.equal(searching.refresh, "searching");
  const failedSearch = failSearchRequest(searching, "Search failed.");
  assert.equal(failedSearch.kind, "ready");
  assert.equal(failedSearch.refresh, "failed");

  const paging = beginSearchRequest(ready, "trail", "paging");
  assert.equal(paging.kind, "ready");
  assert.equal(paging.refresh, "paging");
  const failedPaging = failSearchRequest(paging, "Next page failed.");
  assert.equal(failedPaging.kind, "ready");
  assert.equal(failedPaging.items.length, 1);
});

test("cursor restart, 401 redirect intent, and tenant reset are typed", () => {
  const ready = toSearchReadyState(decodeSearchResponse(apiPayload));
  const restarted = restartSearchFromFirstPage(ready);
  assert.ok(restarted.kind === "ready" || restarted.kind === "zero_results");
  assert.equal(restarted.requestedCursor, null);

  assert.deepEqual(searchErrorToIntent(new ApiClientError("expired", "unauthenticated", 401)), { kind: "unauthenticated" });
  assert.deepEqual(searchErrorToIntent(new ApiClientError("denied", "forbidden", 403)), {
    kind: "forbidden",
    message: "You do not have permission to search supplier products.",
  });
  assert.equal(searchErrorToIntent(new ApiClientError("down", "network")).kind, "general_failure");
  assert.deepEqual(searchIdleState(["catalog.product:read"], "tenant_acme", ready), {
    kind: "idle",
    tenantId: "tenant_acme",
  } satisfies SearchFeatureState);
});

test("failure handling clears stale results for 403 and keeps retry paths typed", () => {
  const ready = toSearchReadyState(decodeSearchResponse(apiPayload));
  const forbidden = applySearchFailure(
    { ...ready, tenantId: "tenant_northstar" },
    new ApiClientError("denied", "forbidden", 403),
  );
  assert.equal(forbidden.kind, "state");
  assert.equal(forbidden.state.kind, "permission_denied");
  assert.equal("items" in forbidden.state, false);

  const initialFailure = applySearchFailure(
    { kind: "initial_loading", tenantId: "tenant_northstar", query: "trail" },
    new ApiClientError("down", "network"),
  );
  assert.equal(initialFailure.kind, "state");
  assert.equal(initialFailure.state.kind, "blocking_error");

  const refreshing = beginSearchRequest(ready, "boots", "changed_query");
  const refreshFailure = applySearchFailure(refreshing, new ApiClientError("down", "network"));
  assert.equal(refreshFailure.kind, "state");
  assert.equal(refreshFailure.state.kind, "ready");
  assert.equal(refreshFailure.state.refresh, "failed");
  assert.equal(refreshFailure.state.items.length, 1);
});

test("search UI renders evidence labels, paging controls, static result title, and no confidence wording", () => {
  const ready = toSearchReadyState(decodeSearchResponse(apiPayload));
  const searching = beginSearchRequest(ready, "trail boots", "changed_query");
  const failed = failSearchRequest(searching, "Search refresh failed.");

  const markup = renderToStaticMarkup(createElement(SearchStateView, { state: failed }));

  assert.match(markup, /Lexical baseline/);
  assert.match(markup, /lexical_postgres_fts_v1/);
  assert.match(markup, /Trail Shoe/);
  assert.match(markup, /SKU-1/);
  assert.match(markup, /title/);
  assert.match(markup, /supplierSku/);
  assert.match(markup, /import_1/);
  assert.doesNotMatch(markup, /\/products\/supplier_product_1/);
  assert.match(markup, /Search refresh failed/);
  assert.doesNotMatch(markup.toLowerCase(), /confidence/);
});

test("blocking error renders retry from page one", () => {
  const markup = renderToStaticMarkup(
    createElement(SearchStateView, {
      state: { kind: "blocking_error", tenantId: "tenant_northstar", query: "trail", message: "Search failed." },
      onRetry: () => undefined,
    }),
  );

  assert.match(markup, /Search failed/);
  assert.match(markup, />Retry</);
});

test("route state handles deep links, navigation reset, and successful submit dedupe", () => {
  const deepLink = routeStateIdentity("trail", null);
  assert.equal(routeStateShouldLoad({ query: "trail", cursor: null }, null), true);
  assert.equal(routeStateShouldLoad({ query: "trail", cursor: null }, deepLink), false);
  assert.equal(routeStateShouldLoad({ query: "trail", cursor: "cursor_2" }, deepLink), true);
  assert.equal(routeStateIdentity("", null), null);
});

test("filter option decoder rejects malformed API data and safe payload contains no tenant or product fields", () => {
  const decoded = decodeFilterOptionsResponse({
    field: "brand",
    items: [{ field: "brand", displayValue: "Northstar", normalizedKey: "northstar" }],
  });
  assert.equal(decoded.items[0].normalizedKey, "northstar");
  assert.equal("tenantId" in decoded.items[0], false);
  assert.throws(() => decodeFilterOptionsResponse({ field: "brand", items: [{ field: "brand", displayValue: 7 }] }));
});

test("filter URL state is canonical and restores query filters and cursor", () => {
  const state = {
    query: "trail",
    filters: {
      brand: ["northstar", "alpine"],
      category: ["footwear"],
      currency: "USD",
      minPrice: "80.00",
      maxPrice: "100.00",
    },
    cursor: "cursor_1",
  };
  const serialized = serializeRouteState(state);
  assert.equal(serialized, "q=trail&category=footwear&brand=alpine&brand=northstar&currency=USD&minPrice=80.00&maxPrice=100.00&cursor=cursor_1");
  assert.deepEqual(routeStateFromParams(new URLSearchParams(serialized)), {
    query: "trail",
    filters: {
      brand: ["alpine", "northstar"],
      category: ["footwear"],
      currency: "USD",
      minPrice: "80.00",
      maxPrice: "100.00",
    },
    cursor: "cursor_1",
  });
});

test("filter state validates price currency, removes chips, and clears all filters", () => {
  const filters = addFilterValue({ brand: [], category: [], currency: null, minPrice: null, maxPrice: null }, "brand", "Northstar");
  assert.deepEqual(filters.brand, ["northstar"]);
  assert.equal(searchFiltersAreValid({ ...filters, minPrice: "80.00" }), false);
  assert.equal(searchFiltersAreValid({ ...filters, currency: "USD", minPrice: "80.00", maxPrice: "100.00" }), true);
  assert.deepEqual(removeFilterValue(filters, "brand", "northstar").brand, []);
  assert.deepEqual(clearFilters(), { brand: [], category: [], currency: null, minPrice: null, maxPrice: null });
});
