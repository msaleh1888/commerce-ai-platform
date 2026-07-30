import type { FullConfig } from "@playwright/test";
import { spawn, type ChildProcessWithoutNullStreams } from "node:child_process";
import { delimiter } from "node:path";
import path from "node:path";

function workerEnvironment(repoRoot: string, databaseURL: string): NodeJS.ProcessEnv {
  return {
    ...process.env,
    COMMERCE_AI_DATABASE_URL: databaseURL,
    COMMERCE_AI_IMPORT_ARTIFACT_ACCESS_KEY: "commerce_ai_import_app",
    COMMERCE_AI_IMPORT_ARTIFACT_BUCKET: "commerce-ai-import-artifacts",
    COMMERCE_AI_IMPORT_ARTIFACT_ENDPOINT_URL: "http://localhost:9000",
    COMMERCE_AI_IMPORT_ARTIFACT_REGION: "us-east-1",
    COMMERCE_AI_IMPORT_ARTIFACT_SECRET_KEY: "commerce_ai_import_app_password",
    COMMERCE_AI_IMPORT_ARTIFACT_USE_TLS: "false",
    COMMERCE_AI_REDIS_URL: "redis://localhost:6379/0",
    COMMERCE_AI_WORKER_BROKER_URL: process.env.COMMERCE_AI_WORKER_BROKER_URL ?? "redis://localhost:6379/0",
    COMMERCE_AI_WORKER_DATABASE_URL: databaseURL,
    COMMERCE_AI_WORKER_ENVIRONMENT: "local",
    COMMERCE_AI_WORKER_IMPORT_ARTIFACT_ACCESS_KEY: "commerce_ai_import_app",
    COMMERCE_AI_WORKER_IMPORT_ARTIFACT_BUCKET: "commerce-ai-import-artifacts",
    COMMERCE_AI_WORKER_IMPORT_ARTIFACT_ENDPOINT_URL: "http://localhost:9000",
    COMMERCE_AI_WORKER_IMPORT_ARTIFACT_REGION: "us-east-1",
    COMMERCE_AI_WORKER_IMPORT_ARTIFACT_SECRET_KEY: "commerce_ai_import_app_password",
    COMMERCE_AI_WORKER_IMPORT_ARTIFACT_USE_TLS: "false",
    COMMERCE_AI_WORKER_QDRANT_URL: "http://localhost:6333",
    COMMERCE_AI_WORKER_REDIS_URL: "redis://localhost:6379/0",
    PYTHONPATH: [
      path.join(repoRoot, "apps", "api", "src"),
      path.join(repoRoot, "apps", "worker", "src"),
      process.env.PYTHONPATH,
    ].filter(Boolean).join(delimiter),
  };
}

export default async function globalSetup(config: FullConfig) {
  void config;
  if (process.env.COMMERCE_AI_E2E_EXTERNAL_WORKER === "true") {
    return undefined;
  }

  const repoRoot = path.resolve(__dirname, "..", "..", "..", "..", "..");
  const databaseURL =
    process.env.COMMERCE_AI_DATABASE_URL ??
    "postgresql+psycopg://commerce_ai:commerce_ai@localhost:5432/commerce_ai";
  const worker = spawn(
    "python",
    [
      "-m",
      "celery",
      "-A",
      "commerce_ai_worker.celery_app",
      "worker",
      "--pool=solo",
      "--loglevel=INFO",
    ],
    {
      cwd: repoRoot,
      env: workerEnvironment(repoRoot, databaseURL),
      windowsHide: true,
    },
  );
  let ready = false;
  const startup = new Promise<void>((resolve, reject) => {
    const timer = setTimeout(() => {
      reject(new Error("Timed out waiting for the catalog import worker to start."));
    }, 30_000);
    const fail = (error: Error) => {
      clearTimeout(timer);
      reject(error);
    };
    worker.once("error", fail);
    worker.stdout.on("data", (chunk: Buffer) => {
      if (chunk.toString().includes("ready")) {
        ready = true;
        clearTimeout(timer);
        resolve();
      }
    });
    worker.stderr.on("data", (chunk: Buffer) => {
      if (chunk.toString().includes("ready")) {
        ready = true;
        clearTimeout(timer);
        resolve();
      }
    });
    worker.once("exit", (code) => {
      if (!ready) fail(new Error(`Catalog import worker exited during startup with code ${code ?? "unknown"}.`));
    });
  });
  await startup;
  return async () => stopWorker(worker);
}

async function stopWorker(worker: ChildProcessWithoutNullStreams): Promise<void> {
  if (worker.exitCode !== null) return;
  await new Promise<void>((resolve) => {
    const timer = setTimeout(resolve, 5_000);
    worker.once("exit", () => {
      clearTimeout(timer);
      resolve();
    });
    worker.kill();
  });
}
