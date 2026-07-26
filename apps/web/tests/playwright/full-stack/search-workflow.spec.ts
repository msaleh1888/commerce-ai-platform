import { expect, test } from "@playwright/test";
import { readFile } from "node:fs/promises";
import path from "node:path";


const fixtureDirectory = path.resolve(process.cwd(), "..", "..", "datasets", "fixtures");
const password = process.env.COMMERCE_AI_E2E_PASSWORD ?? "local-only-test-password";

test("customer searches imported supplier products with lexical evidence and tenant isolation", async ({ page }, testInfo) => {
  const suffix = `${testInfo.project.name}-${Date.now()}`.toUpperCase();
  const validFixture = (await readFile(path.join(fixtureDirectory, "manual-valid-catalog-import.csv"), "utf8"))
    .replace("SKU-M3-001", `SKU-M4-SEARCH-${suffix}`)
    .replace("MPN-M3-001", `MPN-M4-SEARCH-${suffix}`)
    .replace("Trailing Shoe", `Search Trail Shoe ${suffix}`);
  const validFilename = `manual-search-catalog-${testInfo.project.name}.csv`;

  await page.goto("/search");
  await expect(page).toHaveURL(/\/sign-in\?returnTo=/);
  await page.getByLabel("Email").fill("nora.manager@northstar.example");
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/search/);
  await expect(page.getByRole("heading", { name: "Search", exact: true })).toBeVisible();
  await expect(page.getByText("Enter a supplier product query.", { exact: true })).toBeVisible();

  await page.goto("/imports");
  await page.getByLabel("Catalog file").setInputFiles({
    buffer: Buffer.from(validFixture),
    mimeType: "text/csv",
    name: validFilename,
  });
  await page.getByRole("button", { name: "Upload" }).click();
  await expect(page.getByRole("heading", { name: validFilename })).toBeVisible();
  const validPanel = page.locator("section").filter({ has: page.getByRole("heading", { name: validFilename }) });
  await expect(validPanel.getByText("completed", { exact: true })).toBeVisible({ timeout: 45_000 });

  await page.goto("/search");
  await page.getByLabel("Product query").fill(`Search Trail Shoe ${suffix}`);
  await page.getByRole("button", { name: "Search" }).click();
  await expect(page.getByRole("heading", { name: `Results for Search Trail Shoe ${suffix}` })).toBeVisible();
  await expect(page.getByText("lexical_postgres_fts_v1")).toBeVisible();
  await expect(page.getByText(`SKU-M4-SEARCH-${suffix}`, { exact: true })).toBeVisible();
  await expect(page.getByText(/Matched fields:/)).toBeVisible();
  await expect(page.getByText(/Source: import_/)).toBeVisible();

  await page.getByLabel("Product query").fill(`MPN-M4-SEARCH-${suffix}`);
  await page.getByRole("button", { name: "Search" }).click();
  await expect(page.getByText(`SKU-M4-SEARCH-${suffix}`, { exact: true })).toBeVisible();
  await expect(page.getByRole("link", { name: `Search Trail Shoe ${suffix}` })).toHaveAttribute("href", /\/products\/supplier_product_/);
  await testInfo.attach(`search-ready-${testInfo.project.name}`, {
    body: await page.screenshot({ fullPage: true }),
    contentType: "image/png",
  });

  await page.getByRole("button", { name: /Sign out/ }).click();
  await expect(page).toHaveURL(/\/sign-in$/);
  await page.getByLabel("Email").clear();
  await page.getByLabel("Email").fill("eli.ops@acme.example");
  await page.getByLabel("Password").clear();
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).not.toHaveURL(/\/sign-in/);
  await page.goto("/search");
  await page.getByLabel("Product query").fill(`SKU-M4-SEARCH-${suffix}`);
  await page.getByRole("button", { name: "Search" }).click();
  await expect(page.getByRole("heading", { name: `No results for SKU-M4-SEARCH-${suffix}` })).toBeVisible();
  await expect(page.getByText(`SKU-M4-SEARCH-${suffix}`, { exact: true })).not.toBeVisible();
  await expect(page.locator("body")).not.toHaveCSS("overflow-x", "scroll");
  await testInfo.attach(`search-isolated-${testInfo.project.name}`, {
    body: await page.screenshot({ fullPage: true }),
    contentType: "image/png",
  });
});
