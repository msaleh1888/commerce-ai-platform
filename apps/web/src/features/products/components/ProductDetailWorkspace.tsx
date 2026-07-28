"use client";

import Link from "next/link";
import { RefreshCw } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { Button, Panel } from "@/components/ui";
import { ApiClientError } from "@/lib/api-client";
import { useCurrentSession } from "@/lib/auth";

import { loadProductDetail } from "../api";
import { productErrorToIntent } from "../state/product-browser-state";
import {
  beginProductDetailRefresh,
  failProductDetailRequest,
  productDetailInitialState,
  toProductDetailReadyState,
  type ProductDetailState,
} from "../state/product-detail-state";
import { ProductEvidencePanel } from "./ProductEvidencePanel";

function detailErrorMessage(error: unknown): string {
  const intent = productErrorToIntent(error);
  if (intent.kind === "show_permission_denied") return "You do not have permission to inspect supplier products.";
  if (intent.kind === "show_not_found") return "This supplier product is not available in the active tenant.";
  if (intent.kind === "show_error") return intent.message;
  return "Supplier product details could not be loaded.";
}

export function ProductDetailWorkspace({ productId }: { readonly productId: string }) {
  const { session } = useCurrentSession();
  const router = useRouter();
  const searchParams = useSearchParams();
  const returnCursor = searchParams.get("cursor");
  const [state, setState] = useState<ProductDetailState>(() =>
    productDetailInitialState(session.allowedCapabilities, session.activeTenant.id, productId),
  );
  const requestGeneration = useRef(0);
  const activeRequest = useRef<AbortController | null>(null);
  const canRead = session.allowedCapabilities.includes("catalog.product:read");

  useEffect(() => {
    activeRequest.current?.abort();
    requestGeneration.current += 1;
    setState(productDetailInitialState(session.allowedCapabilities, session.activeTenant.id, productId, state));
    if (canRead) void loadDetail();
  }, [session.activeTenant.id, session.allowedCapabilities, productId]);

  async function loadDetail() {
    if (!canRead) return;
    const generation = requestGeneration.current + 1;
    requestGeneration.current = generation;
    activeRequest.current?.abort();
    const controller = new AbortController();
    activeRequest.current = controller;
    setState((current) => beginProductDetailRefresh(current));
    try {
      const detail = await loadProductDetail({ productId, signal: controller.signal });
      if (requestGeneration.current !== generation) return;
      setState(toProductDetailReadyState(detail, session.activeTenant.id));
    } catch (error) {
      if (error instanceof ApiClientError && error.kind === "aborted") return;
      const intent = productErrorToIntent(error);
      if (intent.kind === "redirect_to_sign_in") {
        setState({ kind: "initial_loading", tenantId: session.activeTenant.id, productId });
        router.replace(`/sign-in?returnTo=${encodeURIComponent(`/products/${productId}`)}`);
        return;
      }
      if (intent.kind === "show_permission_denied") {
        setState({
          kind: "permission_denied",
          tenantId: session.activeTenant.id,
          message: "catalog.product:read is required to inspect supplier products.",
        });
        return;
      }
      if (requestGeneration.current === generation) {
        setState((current) =>
          failProductDetailRequest(current, detailErrorMessage(error), intent.kind === "show_not_found" ? "not_found" : "error"),
        );
      }
    } finally {
      if (requestGeneration.current === generation) activeRequest.current = null;
    }
  }

  const productsHref = returnCursor ? `/products?cursor=${encodeURIComponent(returnCursor)}` : "/products";
  return (
    <div className="mx-auto flex w-full max-w-7xl flex-col gap-4">
      <ProductDetailStateView onRefresh={state.kind === "ready" ? loadDetail : undefined} productsHref={productsHref} state={state} />
    </div>
  );
}

export function ProductDetailStateView({
  onRefresh,
  productsHref = "/products",
  state,
}: {
  readonly onRefresh?: () => void;
  readonly productsHref?: string;
  readonly state: ProductDetailState;
}) {
  if (state.kind === "permission_denied") {
    return <Panel title="Supplier product"><p className="text-sm text-text-muted">{state.message}</p></Panel>;
  }
  if (state.kind === "initial_loading") {
    return <Panel title="Supplier product"><p className="text-sm text-text-muted">Loading supplier product evidence.</p></Panel>;
  }
  if (state.kind === "not_found") {
    return (
      <Panel actions={<Link className="text-sm font-medium text-accent-deep hover:underline" href="/products">Back to products</Link>} title="Supplier product unavailable">
        <p className="text-sm text-text-muted">{state.message}</p>
      </Panel>
    );
  }
  if (state.kind === "blocking_error") {
    return (
      <Panel title="Supplier product">
        <p className="text-sm text-status-failed">{state.message}</p>
      </Panel>
    );
  }
  return (
    <Panel
      actions={
        <div className="flex flex-wrap justify-end gap-2">
          <Link className="self-center text-sm font-medium text-accent-deep hover:underline" href={productsHref}>Back to products</Link>
          {onRefresh ? <Button onClick={onRefresh} type="button" variant="secondary">Refresh</Button> : null}
        </div>
      }
      description={`${state.detail.importId} row ${state.detail.sourceRowNumber}`}
      title={state.detail.title}
    >
      {state.refresh === "refreshing" ? (
        <p className="mb-3 flex items-center gap-2 text-sm text-text-muted"><RefreshCw aria-hidden="true" size={14} /> Refreshing detail while preserving current evidence.</p>
      ) : null}
      {state.refresh === "failed" ? <p className="mb-3 text-sm text-status-failed">{state.refreshMessage}</p> : null}
      <ProductEvidencePanel detail={state.detail} />
    </Panel>
  );
}
