import { defineConfig, devices } from "@playwright/test";
import { delimiter } from "node:path";
import path from "node:path";


const webRoot = __dirname;
const repoRoot = path.resolve(webRoot, "..", "..");
const baseURL = process.env.COMMERCE_AI_E2E_BASE_URL ?? "http://localhost:3000";
const apiBaseURL = process.env.NEXT_PUBLIC_COMMERCE_AI_API_BASE_URL ?? "http://localhost:8000";
const databaseURL = process.env.COMMERCE_AI_DATABASE_URL ?? "postgresql+psycopg://commerce_ai:commerce_ai@localhost:5432/commerce_ai";
const apiPort = new URL(apiBaseURL).port || "8000";
const webPort = new URL(baseURL).port || "3000";

export default defineConfig({
  expect: { timeout: 15_000 },
  forbidOnly: Boolean(process.env.CI),
  fullyParallel: false,
  globalSetup: path.join(webRoot, "tests", "playwright", "full-stack", "global-setup.ts"),
  outputDir: "tests/playwright/.artifacts/full-stack-results",
  reporter: [["list"], ["html", { open: "never", outputFolder: "tests/playwright/.artifacts/full-stack-report" }]],
  retries: process.env.CI ? 1 : 0,
  testDir: "tests/playwright/full-stack",
  timeout: 90_000,
  workers: 1,
  use: {
    baseURL,
    trace: "retain-on-failure",
    video: "retain-on-failure",
  },
  webServer: [
    {
      command: `python -m uvicorn commerce_ai_api.main:app --host 0.0.0.0 --port ${apiPort}`,
      cwd: repoRoot,
      env: {
        COMMERCE_AI_DATABASE_URL: databaseURL,
        COMMERCE_AI_ENVIRONMENT: "local",
        COMMERCE_AI_IMPORT_ARTIFACT_ACCESS_KEY: "commerce_ai_import_app",
        COMMERCE_AI_IMPORT_ARTIFACT_BUCKET: "commerce-ai-import-artifacts",
        COMMERCE_AI_IMPORT_ARTIFACT_ENDPOINT_URL: "http://localhost:9000",
        COMMERCE_AI_IMPORT_ARTIFACT_REGION: "us-east-1",
        COMMERCE_AI_IMPORT_ARTIFACT_SECRET_KEY: "commerce_ai_import_app_password",
        COMMERCE_AI_IMPORT_ARTIFACT_USE_TLS: "false",
        COMMERCE_AI_QDRANT_URL: "http://localhost:6333",
        COMMERCE_AI_REDIS_URL: "redis://localhost:6379/0",
        COMMERCE_AI_WEB_ORIGIN: baseURL,
        PYTHONPATH: [
          path.join(repoRoot, "apps", "api", "src"),
          path.join(repoRoot, "apps", "worker", "src"),
        ].join(delimiter),
      },
      reuseExistingServer: true,
      timeout: 120_000,
      url: `${apiBaseURL}/ready`,
    },
    {
      command: `npm run dev -- --port ${webPort}`,
      cwd: webRoot,
      env: {
        NEXT_PUBLIC_COMMERCE_AI_API_BASE_URL: apiBaseURL,
      },
      reuseExistingServer: true,
      timeout: 120_000,
      url: baseURL,
    },
  ],
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 1024 } } },
    { name: "mobile", use: { ...devices["Pixel 5"], viewport: { width: 390, height: 844 } } },
  ],
});
