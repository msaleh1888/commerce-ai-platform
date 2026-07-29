export type ProductBrowserRoute = {
  readonly cursor: string | null;
  readonly lifecycleStatuses: readonly ("active" | "inactive" | "unknown")[];
  readonly limit: number;
};

export const DEFAULT_PRODUCT_BROWSER_LIMIT = 50;
export const DEFAULT_PRODUCT_LIFECYCLE_STATUSES = ["active", "unknown"] as const;

export function parseProductBrowserRoute(searchParams: URLSearchParams): ProductBrowserRoute {
  const rawCursor = searchParams.get("cursor");
  const rawLimit = Number(searchParams.get("limit"));
  const lifecycleStatuses = canonicalLifecycleStatuses(searchParams.getAll("lifecycleStatus"));
  return {
    cursor: rawCursor && rawCursor.trim() ? rawCursor : null,
    lifecycleStatuses,
    limit: Number.isInteger(rawLimit) && rawLimit >= 1 && rawLimit <= 100 ? rawLimit : DEFAULT_PRODUCT_BROWSER_LIMIT,
  };
}

export function productBrowserRouteHref(route: ProductBrowserRoute): string {
  const params = new URLSearchParams();
  if (route.cursor) params.set("cursor", route.cursor);
  if (route.lifecycleStatuses.join(",") !== "active,unknown") {
    for (const status of route.lifecycleStatuses) params.append("lifecycleStatus", status);
  }
  if (route.limit !== DEFAULT_PRODUCT_BROWSER_LIMIT) params.set("limit", String(route.limit));
  const query = params.toString();
  return `/products${query ? `?${query}` : ""}`;
}

export function productDetailHref(productId: string, route: ProductBrowserRoute): string {
  return productBrowserRouteHref(route).replace("/products", `/products/${encodeURIComponent(productId)}`);
}

export function productBrowserRouteKey(route: ProductBrowserRoute): string {
  return `${route.limit}:${route.lifecycleStatuses.join(",")}:${route.cursor ?? ""}`;
}

export function sameProductBrowserRoute(left: ProductBrowserRoute, right: ProductBrowserRoute): boolean {
  return left.cursor === right.cursor && left.limit === right.limit && left.lifecycleStatuses.join(",") === right.lifecycleStatuses.join(",");
}

export function canonicalLifecycleStatuses(values: readonly string[]): readonly ("active" | "inactive" | "unknown")[] {
  const valid = new Set(["active", "inactive", "unknown"]);
  const statuses = [...new Set(values.map((value) => value.trim().toLowerCase()).filter((value) => valid.has(value)))] as (
    | "active"
    | "inactive"
    | "unknown"
  )[];
  return statuses.length > 0 ? statuses.sort() : DEFAULT_PRODUCT_LIFECYCLE_STATUSES;
}
