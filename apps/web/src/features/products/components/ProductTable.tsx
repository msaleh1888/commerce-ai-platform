import Link from "next/link";

import type { ProductListItem } from "../schemas/view-model";

function textOrDash(value: string | null): string {
  return value && value.trim() ? value : "-";
}

function productHref(productId: string, cursor: string | null, limit: number): string {
  const params = new URLSearchParams();
  if (cursor) params.set("cursor", cursor);
  if (limit !== 50) params.set("limit", String(limit));
  const query = params.toString();
  return `/products/${productId}${query ? `?${query}` : ""}`;
}

export function ProductTable({
  currentCursor,
  items,
  limit,
}: {
  readonly currentCursor: string | null;
  readonly items: readonly ProductListItem[];
  readonly limit: number;
}) {
  return (
    <div className="overflow-x-auto">
      <table className="min-w-full text-left text-sm">
        <thead className="border-b border-border text-xs uppercase text-text-muted">
          <tr>
            <th className="py-2 pr-4">Product</th>
            <th className="py-2 pr-4">Supplier SKU</th>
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
                <Link className="font-medium text-accent-deep hover:underline" href={productHref(item.id, currentCursor, limit)}>
                  {item.title}
                </Link>
                <p className="mt-1 text-xs text-text-muted">Updated {item.updatedAt}</p>
              </td>
              <td className="py-3 pr-4 font-mono text-xs">{item.supplierSku}</td>
              <td className="py-3 pr-4 text-text-secondary">{textOrDash(item.brand)}</td>
              <td className="py-3 pr-4 text-text-secondary">{textOrDash(item.category)}</td>
              <td className="py-3 pr-4">{`${item.price} ${item.currency}`}</td>
              <td className="py-3 pr-4 text-xs text-text-muted">{`${item.importId} row ${item.sourceRowNumber}`}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
