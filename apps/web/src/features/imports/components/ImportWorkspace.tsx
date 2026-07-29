"use client";

import { FileUp, RefreshCw } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { Button, Panel, StatusBadge } from "@/components/ui";
import { ApiClientError } from "@/lib/api-client";
import { useCurrentSession } from "@/lib/auth";

import { createCatalogSource, listCatalogSources, loadImportDetail, uploadSupplierCatalog } from "../api/imports";
import type { CatalogSource, ImportDetail, ImportFeatureState } from "../schemas/view-model";
import {
  beginImportRefresh,
  failImportRefresh,
  shouldRefreshImportStatus,
  toImportFeatureState,
} from "../schemas/view-model";

const statusTone: Record<ImportDetail["status"], "processing" | "ready" | "failed" | "review" | "inactive"> = {
  completed: "ready",
  failed: "failed",
  partial: "review",
  processing: "processing",
  queued: "inactive",
};

function detailErrorMessage(error: unknown): string {
  if (!(error instanceof ApiClientError)) return "Import details could not be loaded.";
  if (error.kind === "forbidden") return "You do not have permission to inspect this import.";
  if (error.kind === "not_found") return "This import is not available in the active tenant.";
  if (error.kind === "unauthenticated") return "Your session has expired. Sign in again.";
  if (error.kind === "network") return "Import status could not be refreshed because the API is unavailable.";
  return "Import details could not be loaded.";
}

function uploadErrorMessage(error: unknown): string {
  if (!(error instanceof ApiClientError)) return "The supplier catalog could not be uploaded.";
  if (error.kind === "validation") return error.message;
  if (error.kind === "forbidden") return "You do not have permission to upload supplier catalogs.";
  if (error.kind === "network") return "The catalog could not be uploaded because the API is unavailable.";
  return "The supplier catalog could not be uploaded.";
}

export function ImportWorkspace() {
  const { session } = useCurrentSession();
  const router = useRouter();
  const searchParams = useSearchParams();
  const urlImportId = searchParams.get("importId");
  const urlAfterRow = Number(searchParams.get("afterRow"));
  const afterRow = Number.isInteger(urlAfterRow) && urlAfterRow > 0 ? urlAfterRow : undefined;
  const [selectedImportId, setSelectedImportId] = useState<string | null>(urlImportId);
  const [state, setState] = useState<ImportFeatureState>(() =>
    toImportFeatureState(null, session.allowedCapabilities),
  );
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [uploadNotice, setUploadNotice] = useState<string | null>(null);
  const [sources, setSources] = useState<readonly CatalogSource[]>([]);
  const [sourceState, setSourceState] = useState<"loading" | "ready" | "error">("loading");
  const [selectedSourceId, setSelectedSourceId] = useState<string>("");
  const [sourceName, setSourceName] = useState("");
  const [creatingSource, setCreatingSource] = useState(false);
  const [refreshSequence, setRefreshSequence] = useState(0);
  const requestGeneration = useRef(0);
  const sourceRequestGeneration = useRef(0);
  const activeSourceRequest = useRef<AbortController | null>(null);
  const activeDetailRequest = useRef<AbortController | null>(null);
  const activeTenantId = useRef(session.activeTenant.id);
  const urlSyncedTenantId = useRef(session.activeTenant.id);
  const canCreateImport = session.allowedCapabilities.includes("catalog.import:create");
  const hasSelectedCurrentSource =
    sourceState === "ready" && sources.some((source) => source.active && source.id === selectedSourceId);

  useEffect(() => {
    const tenantChanged = activeTenantId.current !== session.activeTenant.id;
    if (tenantChanged) {
      activeTenantId.current = session.activeTenant.id;
      activeSourceRequest.current?.abort();
      activeDetailRequest.current?.abort();
      sourceRequestGeneration.current += 1;
      requestGeneration.current += 1;
      setSources([]);
      setSelectedSourceId("");
      setSourceName("");
      setUploadError(null);
      setUploadNotice(null);
      setSelectedImportId(null);
      setState(toImportFeatureState(null, session.allowedCapabilities));
      if (urlImportId) router.replace("/imports");
    }
    if (!session.allowedCapabilities.includes("catalog.import:read")) {
      setSources([]);
      setSelectedSourceId("");
      setSourceState("ready");
      return;
    }
    const controller = new AbortController();
    const generation = sourceRequestGeneration.current + 1;
    sourceRequestGeneration.current = generation;
    activeSourceRequest.current?.abort();
    activeSourceRequest.current = controller;
    setSources([]);
    setSelectedSourceId("");
    setSourceState("loading");
    listCatalogSources({ signal: controller.signal })
      .then((items) => {
        if (sourceRequestGeneration.current !== generation) return;
        setSources(items);
        setSelectedSourceId(items.find((source) => source.active)?.id || "");
        setSourceState("ready");
      })
      .catch((error: unknown) => {
        if (error instanceof ApiClientError && error.kind === "aborted") return;
        if (sourceRequestGeneration.current === generation) setSourceState("error");
      })
      .finally(() => {
        if (sourceRequestGeneration.current === generation) activeSourceRequest.current = null;
      });
    return () => controller.abort();
  }, [router, session.activeTenant.id, session.allowedCapabilities]);

  useEffect(() => {
    if (urlSyncedTenantId.current !== session.activeTenant.id) {
      urlSyncedTenantId.current = session.activeTenant.id;
      if (urlImportId) {
        setSelectedImportId(null);
        return;
      }
    }
    setSelectedImportId(urlImportId);
  }, [session.activeTenant.id, urlImportId]);

  useEffect(() => {
    if (!session.allowedCapabilities.includes("catalog.import:read")) {
      setState(toImportFeatureState(null, session.allowedCapabilities));
      return;
    }
    if (!selectedImportId) {
      setState(toImportFeatureState(null, session.allowedCapabilities));
      return;
    }

    const controller = new AbortController();
    const generation = requestGeneration.current + 1;
    requestGeneration.current = generation;
    activeDetailRequest.current?.abort();
    activeDetailRequest.current = controller;
    let refreshTimer: number | undefined;
    setState((current) => beginImportRefresh(current, session.allowedCapabilities));

    loadImportDetail(selectedImportId, { afterRow, signal: controller.signal })
      .then((detail) => {
        if (requestGeneration.current !== generation) return;
        setState(toImportFeatureState(detail, session.allowedCapabilities));
        if (shouldRefreshImportStatus(detail.status)) {
          refreshTimer = window.setTimeout(() => setRefreshSequence((sequence) => sequence + 1), 1_500);
        }
      })
      .catch((error: unknown) => {
        if (error instanceof ApiClientError && error.kind === "aborted") return;
        if (requestGeneration.current === generation) {
          setState((current) => failImportRefresh(current, detailErrorMessage(error)));
        }
      })
      .finally(() => {
        if (requestGeneration.current === generation) activeDetailRequest.current = null;
      });

    return () => {
      controller.abort();
      if (refreshTimer !== undefined) window.clearTimeout(refreshTimer);
    };
  }, [afterRow, selectedImportId, session.allowedCapabilities, refreshSequence]);

  function updateImportUrl(importId: string, nextAfterRow?: number) {
    const params = new URLSearchParams();
    params.set("importId", importId);
    if (nextAfterRow !== undefined) params.set("afterRow", String(nextAfterRow));
    router.replace(`/imports?${params.toString()}`);
  }

  async function onUpload(formData: FormData) {
    if (!canCreateImport || uploading || !hasSelectedCurrentSource) return;
    const file = formData.get("file");
    if (!(file instanceof File)) return;
    activeDetailRequest.current?.abort();
    requestGeneration.current += 1;
    setUploading(true);
    setUploadError(null);
    setUploadNotice(null);
    try {
      if (!hasSelectedCurrentSource) {
        setUploadError("Select an active catalog source before uploading.");
        return;
      }
      const result = await uploadSupplierCatalog(file, selectedSourceId);
      setSelectedImportId(result.id);
      updateImportUrl(result.id);
      setRefreshSequence((sequence) => sequence + 1);
      if (result.kind === "duplicate") {
        setUploadNotice(result.message);
      }
    } catch (error) {
      if (error instanceof ApiClientError && error.kind === "unauthenticated") {
        router.replace("/sign-in?returnTo=%2Fimports");
        return;
      }
      setUploadError(uploadErrorMessage(error));
    } finally {
      setUploading(false);
    }
  }

  return (
    <div className="mx-auto flex w-full max-w-7xl flex-col gap-4">
      <Panel
        actions={
          selectedImportId ? (
            <Button
              disabled={state.kind === "ready" && state.refresh === "refreshing"}
              onClick={() => setRefreshSequence((sequence) => sequence + 1)}
              type="button"
              variant="secondary"
            >
              <RefreshCw aria-hidden="true" className={state.kind === "ready" && state.refresh === "refreshing" ? "animate-spin" : ""} size={16} />
              Refresh
            </Button>
          ) : null
        }
        description="Upload an approved CSV or JSON supplier catalog and inspect the tenant-scoped processing result."
        title="Supplier Imports"
      >
        {canCreateImport ? (
          <form action={onUpload}>
            <ImportSourceControlsView
              canCreateImport={canCreateImport}
              creatingSource={creatingSource}
              onSourceNameChange={setSourceName}
              onSourceSelect={setSelectedSourceId}
              selectedSourceId={selectedSourceId}
              sourceName={sourceName}
              sourceState={sourceState}
              sources={sources}
              uploading={uploading}
            />
          </form>
        ) : (
          <p className="text-sm text-text-muted">Your role can inspect imports but cannot create them.</p>
        )}
        {uploadError && <p className="mt-3 text-sm text-status-failed">{uploadError}</p>}
        {sourceState === "loading" && <p className="mt-3 text-sm text-text-muted">Loading catalog sources.</p>}
        {sourceState === "error" && <p className="mt-3 text-sm text-status-failed">Catalog sources could not be loaded.</p>}
        {canCreateImport && (
          <div className="mt-3 flex flex-col gap-2 border-t border-border pt-3 sm:flex-row">
            <Button
              disabled={creatingSource || sourceState !== "ready" || !sourceName.trim()}
              onClick={async () => {
                setCreatingSource(true);
                setUploadError(null);
                try {
                  const source = await createCatalogSource(sourceName);
                  setSources((current) => current.some((item) => item.id === source.id) ? current : [...current, source]);
                  setSelectedSourceId(source.id);
                  setSourceName("");
                  setSourceState("ready");
                } catch (error) {
                  setUploadError(uploadErrorMessage(error));
                } finally {
                  setCreatingSource(false);
                }
              }}
              type="button"
              variant="secondary"
            >
              {creatingSource ? "Creating" : "Create source"}
            </Button>
          </div>
        )}
        {uploadNotice && <p className="mt-3 text-sm text-status-ready">{uploadNotice}</p>}
      </Panel>
      <ImportStateView
        onFirstPage={selectedImportId && afterRow ? () => updateImportUrl(selectedImportId) : undefined}
        onNextPage={
          selectedImportId && state.kind === "ready" && state.detail.productsPage.nextAfterRow !== null
            ? () => updateImportUrl(selectedImportId, state.detail.productsPage.nextAfterRow ?? undefined)
            : undefined
        }
        state={state}
      />
    </div>
  );
}

export function ImportSourceControlsView({
  canCreateImport,
  creatingSource,
  onSourceNameChange,
  onSourceSelect,
  selectedSourceId,
  sourceName,
  sourceState,
  sources,
  uploading,
}: {
  readonly canCreateImport: boolean;
  readonly creatingSource: boolean;
  readonly onSourceNameChange: (value: string) => void;
  readonly onSourceSelect: (value: string) => void;
  readonly selectedSourceId: string;
  readonly sourceName: string;
  readonly sourceState: "loading" | "ready" | "error";
  readonly sources: readonly CatalogSource[];
  readonly uploading: boolean;
}) {
  const hasSelectedCurrentSource =
    sourceState === "ready" && sources.some((source) => source.active && source.id === selectedSourceId);
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
        <label className="flex min-w-0 flex-1 flex-col gap-1 text-sm font-medium text-text-secondary">
          Catalog source
          <select
            className="min-h-10 border border-border bg-surface px-3 py-2 text-sm text-text-primary"
            disabled={uploading || sourceState !== "ready"}
            onChange={(event) => onSourceSelect(event.currentTarget.value)}
            value={selectedSourceId}
          >
            <option value="">Select source</option>
            {sources.map((source) => (
              <option disabled={!source.active} key={source.id} value={source.id}>{source.displayName}</option>
            ))}
          </select>
        </label>
        <label className="flex min-w-0 flex-1 flex-col gap-1 text-sm font-medium text-text-secondary">
          Catalog file
          <input
            accept=".csv,.json,text/csv,application/json"
            className="min-h-10 border border-border bg-surface px-3 py-2 text-sm text-text-primary"
            disabled={uploading || !hasSelectedCurrentSource}
            name="file"
            type="file"
          />
        </label>
        <Button disabled={uploading || !hasSelectedCurrentSource} type="submit">
          <FileUp aria-hidden="true" size={16} />
          {uploading ? "Uploading" : "Upload"}
        </Button>
      </div>
      {canCreateImport ? (
        <input
          className="min-h-10 min-w-0 flex-1 border border-border bg-surface px-3 py-2 text-sm text-text-primary"
          disabled={creatingSource || sourceState !== "ready"}
          onChange={(event) => onSourceNameChange(event.currentTarget.value)}
          placeholder="New source name"
          value={sourceName}
        />
      ) : null}
    </div>
  );
}

export function ImportStateView({
  onFirstPage,
  onNextPage,
  state,
}: {
  readonly onFirstPage?: () => void;
  readonly onNextPage?: () => void;
  readonly state: ImportFeatureState;
}) {
  if (state.kind !== "ready") {
    const title =
      state.kind === "permission_denied"
        ? "Permission required"
        : state.kind === "empty"
          ? "No import selected"
          : state.kind === "loading"
            ? "Loading import"
            : "Import unavailable";
    return (
      <Panel title={title}>
        <p className="text-sm text-text-muted">{state.message}</p>
      </Panel>
    );
  }

  const { detail } = state;
  return (
    <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_22rem]">
      <Panel
        actions={<StatusBadge tone={statusTone[detail.status]}>{detail.status}</StatusBadge>}
        className="min-w-0"
        description={`${detail.counts.accepted} accepted, ${detail.counts.rejected} rejected`}
        title={detail.source.filename}
      >
        {state.refresh === "failed" && <p className="mb-3 text-sm text-status-failed">{state.refreshMessage}</p>}
        <div className="overflow-x-auto">
          <table className="min-w-full text-left text-sm">
            <thead className="border-b border-border text-xs uppercase text-text-muted">
              <tr>
                <th className="py-2 pr-3">Row</th><th className="py-2 pr-3">SKU</th><th className="py-2 pr-3">Lifecycle</th><th className="py-2 pr-3">Title</th><th className="py-2 pr-3">Price</th><th className="py-2 pr-3">Raw source</th>
              </tr>
            </thead>
            <tbody>
              {detail.productsPage.items.map((product) => (
                <tr className="border-b border-border last:border-0" key={product.id}>
                  <td className="py-2 pr-3">{product.sourceRowNumber}</td>
                  <td className="py-2 pr-3 font-medium text-text-primary">{product.supplierSku}</td>
                  <td className="py-2 pr-3">{product.lifecycleStatus}</td>
                  <td className="py-2 pr-3">{product.title}</td>
                  <td className="py-2 pr-3">{`${product.price} ${product.currency}`}</td>
                  <td className="max-w-md break-words py-2 pr-3 text-text-muted">{JSON.stringify(product.rawSource)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {detail.rowFailures.length > 0 && (
          <div className="mt-4 border-t border-border pt-3">
            <h3 className="text-sm font-semibold text-text-primary">Rejected rows</h3>
            <ul className="mt-2 space-y-1 text-sm text-text-muted">
              {detail.rowFailures.map((failure) => (
                <li key={`${failure.sourceRowNumber}-${failure.reasonCode}`}>
                  {`Row ${failure.sourceRowNumber}: ${failure.reasonCode} (${failure.evidenceReference})`}
                </li>
              ))}
            </ul>
          </div>
        )}
        {(onFirstPage || onNextPage) && (
          <div className="mt-3 flex justify-end gap-2 border-t border-border pt-3">
            {onFirstPage && <Button onClick={onFirstPage} type="button" variant="secondary">First page</Button>}
            {onNextPage && <Button onClick={onNextPage} type="button" variant="secondary">Next page</Button>}
          </div>
        )}
      </Panel>
      <Panel className="min-w-0" title="Provenance">
        <dl className="space-y-3 text-sm">
          <div><dt className="text-text-muted">SHA-256</dt><dd className="break-all font-mono text-xs text-text-primary">{detail.source.sha256}</dd></div>
          <div><dt className="text-text-muted">Mapping</dt><dd>{detail.productsPage.items[0]?.provenance.mappingVersion ?? "m3_supplier_v1"}</dd></div>
          <div>
            <dt className="text-text-muted">Catalog source</dt>
            <dd>{detail.productsPage.items[0]?.catalogSourceDisplayName ?? "No accepted rows"}</dd>
            {detail.productsPage.items[0] ? <dd className="break-all font-mono text-xs text-text-muted">{detail.productsPage.items[0].catalogSourceId}</dd> : null}
          </div>
        </dl>
        <h3 className="mt-5 text-sm font-semibold text-text-primary">Audit history</h3>
        <ol className="mt-2 space-y-2 text-sm text-text-muted">
          {detail.auditHistory.map((event) => <li key={`${event.eventType}-${event.createdAt}`}>{event.message}</li>)}
        </ol>
      </Panel>
    </div>
  );
}
