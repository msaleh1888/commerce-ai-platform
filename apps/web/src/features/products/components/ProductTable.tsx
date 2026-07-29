import Link from "next/link";

import type { ProductListItem } from "../schemas/view-model";
import { productDetailHref, type ProductBrowserRoute } from "../state/product-browser-route";

function textOrDash(value: string | null): string {
  return value && value.trim() ? value : "-";
}

function lifecycleClass(status: ProductListItem["lifecycleStatus"]): string {
  if (status === "active") return "border-status-ready/40 text-status-ready";
  if (status === "inactive") return "border-status-failed/40 text-status-failed";
  return "border-border text-text-muted";
}

export function ProductTable({
  items,
  route,
}: {
  readonly items: readonly ProductListItem[];
  readonly route: ProductBrowserRoute;
}) {
  return (
    <div className="overflow-x-auto">
      <table className="min-w-full text-left text-sm">
        <thead className="border-b border-border text-xs uppercase text-text-muted">
          <tr>
            <th className="py-2 pr-4">Product</th>
            <th className="py-2 pr-4">Supplier SKU</th>
            <th className="py-2 pr-4">Lifecycle</th>
            <th className="py-2 pr-4">Brand</th>
            <th className="py-2 pr-4">Category</th>
            <th className="py-2 pr-4">Price</th>
            <th className="py-2 pr-4">Source</th>
          </tr>
        </thead>
        <tbody>
          {items.map((item) => (
            <tr className="border-b border-border align-top last:border-0" key={item.id}>
              <td className="max-w-md py-3 pr-4">
                <Link className="font-medium text-accent-deep hover:underline" href={productDetailHref(item.id, route)}>
                  {item.title}
                </Link>
                <p className="mt-1 text-xs text-text-muted">Updated {item.updatedAt}</p>
              </td>
              <td className="py-3 pr-4 font-mono text-xs">{item.supplierSku}</td>
              <td className="py-3 pr-4">
                <span className={`inline-flex border px-2 py-1 text-xs ${lifecycleClass(item.lifecycleStatus)}`}>
                  {item.lifecycleStatus}
                </span>
              </td>
              <td className="py-3 pr-4 text-text-secondary">{textOrDash(item.brand)}</td>
              <td className="py-3 pr-4 text-text-secondary">{textOrDash(item.category)}</td>
              <td className="py-3 pr-4">{`${item.price} ${item.currency}`}</td>
              <td className="py-3 pr-4 text-xs text-text-muted">
                <p className="font-medium text-text-secondary">{item.catalogSourceDisplayName ?? "Unknown source"}</p>
                <p className="break-all">{item.catalogSourceId}</p>
                <p>{`${item.importId} row ${item.sourceRowNumber}`}</p>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
