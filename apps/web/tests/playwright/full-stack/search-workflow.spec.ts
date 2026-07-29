import { expect, test } from "@playwright/test";
const password = process.env.COMMERCE_AI_E2E_PASSWORD ?? "local-only-test-password";

function visibleText(page: import("@playwright/test").Page, text: string) {
  return page.getByText(text, { exact: true }).filter({ visible: true });
}

function visibleTextPattern(page: import("@playwright/test").Page, pattern: RegExp) {
  return page.getByText(pattern).filter({ visible: true });
}

test("customer searches imported supplier products with lexical evidence and tenant isolation", async ({ page }, testInfo) => {
  const suffix = `${testInfo.project.name}-${Date.now()}`.toUpperCase();
  const validFixture = [
    "supplier_sku,title,brand,category,price,currency,gtin,mpn,availability_status",
    `NS-SHOE-${suffix},Northstar Trail Shoe ${suffix},Northstar,Footwear,89.99,USD,1234567890123,MPN-NS-SHOE-${suffix},active`,
    `NS-PACK-${suffix},Northstar Trail Pack ${suffix},Northstar,Packs,49.99,USD,1234567890124,MPN-NS-PACK-${suffix},`,
    `NS-INACTIVE-${suffix},Northstar Inactive Trail Shoe ${suffix},Northstar,Footwear,59.99,USD,1234567890127,MPN-NS-INACTIVE-${suffix},inactive`,
    `ALP-SHOE-${suffix},Northstar Trail Shoe Premium ${suffix},Alpine,Footwear,149.00,USD,1234567890125,MPN-ALP-SHOE-${suffix},active`,
    `ALP-EUR-${suffix},Northstar Trail Shoe EUR ${suffix},Alpine,Footwear,99.00,EUR,1234567890126,MPN-ALP-EUR-${suffix},active`,
  ].join("\n");
  const validFilename = `manual-search-catalog-${testInfo.project.name}.csv`;
  const sourceName = `M4 Search Source ${suffix}`;

  await page.goto("/search");
  await expect(page).toHaveURL(/\/sign-in\?returnTo=/);
  await page.getByLabel("Email").fill("nora.manager@northstar.example");
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/search/);
  await expect(page.getByRole("heading", { name: "Search", exact: true })).toBeVisible();
  await expect(page.getByText("Enter a supplier product query.", { exact: true })).toBeVisible();

  await page.goto("/imports");
  await page.getByPlaceholder("New source name").fill(sourceName);
  await page.getByRole("button", { name: "Create source" }).click();
  await expect(page.getByLabel("Catalog source")).toHaveValue(/catalog_source_/);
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
  await expect(visibleText(page, `NS-SHOE-${suffix}`).first()).toBeVisible();
  await expect(visibleText(page, `NS-INACTIVE-${suffix}`)).toHaveCount(0);
  await expect(visibleTextPattern(page, /Matched fields:/).first()).toBeVisible();
  await expect(visibleTextPattern(page, new RegExp(`Source: ${sourceName}`)).first()).toBeVisible();
  await page.getByLabel("inactive").check();
  await page.getByRole("button", { name: "Apply filters" }).click();
  await expect(visibleText(page, `NS-INACTIVE-${suffix}`).first()).toBeVisible();

  await page.getByLabel("Product query").fill(`Trail ${suffix}`);
  await page.getByRole("button", { name: "Search" }).click();
  await expect(page.getByRole("heading", { name: `Results for Trail ${suffix}` })).toBeVisible();
  await expect(visibleText(page, `NS-SHOE-${suffix}`).first()).toBeVisible();
  await page.getByLabel("Brand").fill("Nor");
  await expect(page.getByRole("option", { name: "Northstar" })).toBeVisible();
  await page.getByRole("option", { name: "Northstar" }).click();
  await expect(page.getByRole("button", { name: "northstar" })).toBeVisible();
  await page.getByLabel("Category").fill("Foot");
  await expect(page.getByRole("option", { name: "Footwear" })).toBeVisible();
  await page.getByRole("option", { name: "Footwear" }).click();
  await page.getByLabel("Currency").fill("USD");
  await page.getByLabel("Minimum price").fill("80.00");
  await page.getByLabel("Maximum price").fill("100.00");
  await page.getByRole("button", { name: "Apply filters" }).click();
  await expect(visibleText(page, `NS-SHOE-${suffix}`).first()).toBeVisible();
  await expect(visibleText(page, `NS-PACK-${suffix}`)).toHaveCount(0);
  await expect(visibleText(page, `ALP-SHOE-${suffix}`)).toHaveCount(0);
  await expect(page.getByText("Brand: northstar")).toBeVisible();
  await expect(page).toHaveURL(/brand=northstar/);

  const filteredUrl = page.url();
  let failedOnce = false;
  await page.route("**/search/products**", async (route) => {
    const url = new URL(route.request().url());
    if (!failedOnce && url.searchParams.get("q") === `Trail ${suffix}` && url.searchParams.get("brand") === "northstar" && !url.searchParams.has("category") && !url.searchParams.has("minPrice")) {
      failedOnce = true;
      await route.abort("failed");
      return;
    }
    await route.continue();
  });
  await page.getByLabel("Minimum price").clear();
  await page.getByLabel("Maximum price").clear();
  await page.getByRole("button", { name: "footwear" }).click();
  await page.getByRole("button", { name: "Apply filters" }).click();
  await expect(page.getByText("Search results could not be loaded.")).toBeVisible();
  await expect(visibleText(page, `NS-SHOE-${suffix}`).first()).toBeVisible();
  await expect(visibleText(page, `NS-PACK-${suffix}`)).toHaveCount(0);
  await page.getByRole("button", { name: "Retry" }).click();
  await expect(visibleText(page, `NS-PACK-${suffix}`).first()).toBeVisible();
  await page.unroute("**/search/products**");
  await page.goBack();
  await expect(page).toHaveURL(filteredUrl);
  await expect(visibleText(page, `NS-PACK-${suffix}`)).toHaveCount(0);
  await page.goForward();
  await expect(visibleText(page, `NS-PACK-${suffix}`).first()).toBeVisible();
  await page.getByRole("button", { name: "Clear all" }).click();
  await expect(visibleText(page, `ALP-SHOE-${suffix}`).first()).toBeVisible();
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
  await expect(visibleText(page, `NS-SHOE-${suffix}`)).toHaveCount(0);
  await expect(page.locator("body")).not.toHaveCSS("overflow-x", "scroll");
  await testInfo.attach(`search-isolated-${testInfo.project.name}`, {
    body: await page.screenshot({ fullPage: true }),
    contentType: "image/png",
  });
});
