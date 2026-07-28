export type ProductBrowserRoute = {
  readonly cursor: string | null;
  readonly limit: number;
};

export const DEFAULT_PRODUCT_BROWSER_LIMIT = 50;

export function parseProductBrowserRoute(searchParams: URLSearchParams): ProductBrowserRoute {
  const rawCursor = searchParams.get("cursor");
  const rawLimit = Number(searchParams.get("limit"));
  return {
    cursor: rawCursor && rawCursor.trim() ? rawCursor : null,
    limit: Number.isInteger(rawLimit) && rawLimit >= 1 && rawLimit <= 100 ? rawLimit : DEFAULT_PRODUCT_BROWSER_LIMIT,
  };
}

export function productBrowserRouteHref(route: ProductBrowserRoute): string {
  const params = new URLSearchParams();
  if (route.cursor) params.set("cursor", route.cursor);
  if (route.limit !== DEFAULT_PRODUCT_BROWSER_LIMIT) params.set("limit", String(route.limit));
  const query = params.toString();
  return `/products${query ? `?${query}` : ""}`;
}

export function productDetailHref(productId: string, route: ProductBrowserRoute): string {
  return productBrowserRouteHref(route).replace("/products", `/products/${encodeURIComponent(productId)}`);
}

export function productBrowserRouteKey(route: ProductBrowserRoute): string {
  return `${route.limit}:${route.cursor ?? ""}`;
}

export function sameProductBrowserRoute(left: ProductBrowserRoute, right: ProductBrowserRoute): boolean {
  return left.cursor === right.cursor && left.limit === right.limit;
}
