import { ProductDetailWorkspace } from "@/features/products";

export default async function ProductDetailPage({ params }: { readonly params: Promise<{ readonly productId: string }> }) {
  const { productId } = await params;
  return <ProductDetailWorkspace productId={productId} />;
}
