import { expect, test } from "@playwright/test";
const password = process.env.COMMERCE_AI_E2E_PASSWORD ?? "local-only-test-password";

test("customer searches imported supplier products with lexical evidence and tenant isolation", async ({ page }, testInfo) => {
  const suffix = `${testInfo.project.name}-${Date.now()}`.toUpperCase();
  const validFixture = [
    "supplier_sku,title,brand,category,price,currency,gtin,mpn",
    `NS-SHOE-${suffix},Northstar Trail Shoe ${suffix},Northstar,Footwear,89.99,USD,1234567890123,MPN-NS-SHOE-${suffix}`,
    `NS-PACK-${suffix},Northstar Trail Pack ${suffix},Northstar,Packs,49.99,USD,1234567890124,MPN-NS-PACK-${suffix}`,
    `ALP-SHOE-${suffix},Northstar Trail Shoe Premium ${suffix},Alpine,Footwear,149.00,USD,1234567890125,MPN-ALP-SHOE-${suffix}`,
    `ALP-EUR-${suffix},Northstar Trail Shoe EUR ${suffix},Alpine,Footwear,99.00,EUR,1234567890126,MPN-ALP-EUR-${suffix}`,
  ].join("\n");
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
  await page.getByLabel("Product query").fill(`Northstar Trail Shoe ${suffix}`);
  await page.getByRole("button", { name: "Search" }).click();
  await expect(page.getByRole("heading", { name: `Results for Northstar Trail Shoe ${suffix}` })).toBeVisible();
  await expect(page.getByText("lexical_postgres_fts_v1")).toBeVisible();
  await expect(page.getByText(`NS-SHOE-${suffix}`, { exact: true })).toBeVisible();
  await expect(page.getByText(/Matched fields:/).first()).toBeVisible();
  await expect(page.getByText(/Source: import_/).first()).toBeVisible();

  await page.getByLabel("Product query").fill(`Trail ${suffix}`);
  await page.getByRole("button", { name: "Search" }).click();
  await expect(page.getByRole("heading", { name: `Results for Trail ${suffix}` })).toBeVisible();
  await expect(page.getByText(`NS-SHOE-${suffix}`, { exact: true })).toBeVisible();
  await page.getByLabel("Brand").fill("Northstar");
  await page.getByRole("button", { name: "Add" }).first().click();
  await page.getByLabel("Category").fill("Footwear");
  await page.getByRole("button", { name: "Add" }).nth(1).click();
  await page.getByLabel("Currency").fill("USD");
  await page.getByLabel("Minimum price").fill("80.00");
  await page.getByLabel("Maximum price").fill("100.00");
  await page.getByRole("button", { name: "Apply filters" }).click();
  await expect(page.getByText(`NS-SHOE-${suffix}`, { exact: true })).toBeVisible();
  await expect(page.getByText(`NS-PACK-${suffix}`, { exact: true })).not.toBeVisible();
  await expect(page.getByText(`ALP-SHOE-${suffix}`, { exact: true })).not.toBeVisible();
  await expect(page.getByText("Brand: northstar")).toBeVisible();
  await expect(page).toHaveURL(/brand=northstar/);

  const filteredUrl = page.url();
  await page.getByLabel("Minimum price").clear();
  await page.getByLabel("Maximum price").clear();
  await page.getByRole("button", { name: "footwear" }).click();
  await page.getByRole("button", { name: "Apply filters" }).click();
  await expect(page.getByText(`NS-PACK-${suffix}`, { exact: true })).toBeVisible();
  await page.goBack();
  await expect(page).toHaveURL(filteredUrl);
  await expect(page.getByText(`NS-PACK-${suffix}`, { exact: true })).not.toBeVisible();
  await page.goForward();
  await expect(page.getByText(`NS-PACK-${suffix}`, { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Clear all" }).click();
  await expect(page.getByText(`ALP-SHOE-${suffix}`, { exact: true })).toBeVisible();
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
  await page.getByLabel("Product query").fill(`Trail ${suffix}`);
  await page.getByRole("button", { name: "Search" }).click();
  await expect(page.getByRole("heading", { name: `No results for Trail ${suffix}` })).toBeVisible();
  await expect(page.getByText(`NS-SHOE-${suffix}`, { exact: true })).not.toBeVisible();
  await expect(page.locator("body")).not.toHaveCSS("overflow-x", "scroll");
  await testInfo.attach(`search-isolated-${testInfo.project.name}`, {
    body: await page.screenshot({ fullPage: true }),
    contentType: "image/png",
  });
});
