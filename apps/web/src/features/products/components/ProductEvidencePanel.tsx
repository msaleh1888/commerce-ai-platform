import type { ProductDetailResponse } from "../schemas/view-model";

function valueOrDash(value: string | number | null): string {
  return value === null || value === "" ? "-" : String(value);
}

function SortedKeyValues({ values }: { readonly values: Record<string, string | number> }) {
  return (
    <div className="max-h-72 overflow-auto border border-border">
      <dl className="divide-y divide-border text-sm">
        {Object.entries(values)
          .sort(([left], [right]) => left.localeCompare(right))
          .map(([key, value]) => (
            <div className="grid grid-cols-1 gap-1 px-3 py-2 sm:grid-cols-[14rem_1fr]" key={key}>
              <dt className="font-mono text-xs text-text-muted">{key}</dt>
              <dd className="min-w-0 whitespace-pre-wrap break-words text-text-secondary">{String(value)}</dd>
            </div>
          ))}
      </dl>
    </div>
  );
}

export function ProductEvidencePanel({ detail }: { readonly detail: ProductDetailResponse }) {
  const normalized = {
    "Supplier SKU": detail.supplierSku,
    Title: detail.title,
    Brand: detail.brand,
    Category: detail.category,
    Price: `${detail.price} ${detail.currency}`,
    GTIN: detail.gtin,
    "Manufacturer part number": detail.manufacturerPartNumber,
  };
  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(0,0.9fr)_minmax(0,1.1fr)]">
      <section className="space-y-3">
        <h2 className="text-base font-semibold text-text-primary">Normalized fields</h2>
        <dl className="grid grid-cols-1 gap-2 text-sm sm:grid-cols-2">
          {Object.entries(normalized).map(([label, value]) => (
            <div className="border border-border p-3" key={label}>
              <dt className="text-xs uppercase text-text-muted">{label}</dt>
              <dd className="mt-1 min-w-0 break-words text-text-primary">{valueOrDash(value)}</dd>
            </div>
          ))}
        </dl>
      </section>
      <section className="space-y-4">
        <div className="space-y-2">
          <h2 className="text-base font-semibold text-text-primary">Import provenance</h2>
          <p className="text-sm font-medium text-text-secondary">{detail.catalogSourceDisplayName ?? "Unknown source"}</p>
          <p className="break-all font-mono text-xs text-text-muted">{detail.catalogSourceId}</p>
          <p className="text-sm text-text-muted">{`${detail.source.importId} row ${detail.source.rowNumber}`}</p>
          <SortedKeyValues values={detail.provenance} />
        </div>
        <div className="space-y-2">
          <h2 className="text-base font-semibold text-text-primary">Original source values</h2>
          <SortedKeyValues values={detail.rawSource} />
        </div>
      </section>
    </div>
  );
}
