import assert from "node:assert/strict";
import test from "node:test";
import React, { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

import { ApiClientError } from "@/lib/api-client";

import { SearchStateView } from "../components/SearchWorkspace";
import { decodeSearchResponse } from "../schemas/view-model";
import {
  beginSearchRequest,
  failSearchRequest,
  restartSearchFromFirstPage,
  searchErrorToIntent,
  searchIdleState,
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

  assert.deepEqual(searchErrorToIntent(new ApiClientError("expired", "unauthenticated", 401)), {
    kind: "redirect_to_sign_in",
  });
  assert.deepEqual(searchIdleState(["catalog.product:read"], "tenant_acme", ready), {
    kind: "idle",
    tenantId: "tenant_acme",
  } satisfies SearchFeatureState);
});

test("search UI renders evidence labels, paging controls, result link, and no confidence wording", () => {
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
  assert.match(markup, /\/products\/supplier_product_1/);
  assert.match(markup, /Search refresh failed/);
  assert.doesNotMatch(markup.toLowerCase(), /confidence/);
});
