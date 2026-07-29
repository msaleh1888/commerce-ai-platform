import { expect, test } from "@playwright/test";


const password = process.env.COMMERCE_AI_E2E_PASSWORD ?? "local-only-test-password";

test("customer browses imported supplier products and sees tenant-safe product evidence", async ({ page }, testInfo) => {
  test.setTimeout(120_000);
  const suffix = `${testInfo.project.name}-${Date.now()}`.toUpperCase();
  const filename = `manual-product-browser-${testInfo.project.name}.csv`;
  const csv = [
    "supplier_sku,title,brand,category,price,currency,gtin,manufacturer_part_number,availability_status",
    `SKU-M4-BROWSER-ACTIVE-${suffix},Browser Active Trail Shoe ${suffix},Northstar,Footwear,89.99,USD,0001112223334,MPN-M4-BROWSER-ACTIVE-${suffix},active`,
    `SKU-M4-BROWSER-INACTIVE-${suffix},Browser Inactive Trail Shoe ${suffix},Northstar,Footwear,79.99,USD,0001112223335,MPN-M4-BROWSER-INACTIVE-${suffix},inactive`,
    `SKU-M4-BROWSER-UNKNOWN-${suffix},Browser Unknown Trail Pack ${suffix},Northstar,Packs,49.99,USD,0001112223336,MPN-M4-BROWSER-UNKNOWN-${suffix},`,
  ].join("\n");

  await page.goto("/products?limit=1");
  await expect(page).toHaveURL(/\/sign-in\?returnTo=/);
  await page.getByLabel("Email").fill("nora.manager@northstar.example");
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/products/);

  await page.goto("/imports");
  await page.getByPlaceholder("New source name").fill(`M4 Browser Source ${suffix}`);
  await page.getByRole("button", { name: "Create source" }).click();
  await expect(page.getByLabel("Catalog source")).toHaveValue(/catalog_source_/);
  await page.getByLabel("Catalog file").setInputFiles({
    buffer: Buffer.from(csv),
    mimeType: "text/csv",
    name: filename,
  });
  await page.getByRole("button", { name: "Upload" }).click();
  await expect(page.getByRole("heading", { name: filename })).toBeVisible();
  const importPanel = page.locator("section").filter({ has: page.getByRole("heading", { name: filename }) });
  await expect(importPanel.getByText("completed", { exact: true })).toBeVisible({ timeout: 75_000 });

  await page.goto("/products?limit=50");
  await expect(page.getByRole("heading", { name: "Supplier products" })).toBeVisible();
  await expect(page.getByText("Accepted supplier-product rows for the active tenant.")).toBeVisible();
  await expect(page.getByText(`SKU-M4-BROWSER-ACTIVE-${suffix}`, { exact: true })).toBeVisible();
  await expect(page.getByText(`SKU-M4-BROWSER-UNKNOWN-${suffix}`, { exact: true })).toBeVisible();
  await expect(page.getByText(`SKU-M4-BROWSER-INACTIVE-${suffix}`, { exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "inactive" }).click();
  await expect(page.getByText(`SKU-M4-BROWSER-INACTIVE-${suffix}`, { exact: true })).toBeVisible();
  await expect(page.getByText("inactive", { exact: true }).first()).toBeVisible();
  await expect(page).toHaveURL(/lifecycleStatus=inactive/);
  const productListUrl = page.url();

  const productLink = page.getByRole("link", { name: `Browser Active Trail Shoe ${suffix}` });
  const detailHref = await productLink.getAttribute("href");
  expect(detailHref).toMatch(/\/products\/supplier_product_/);
  await Promise.all([
    page.waitForURL(/\/products\/supplier_product_/),
    productLink.click(),
  ]);
  const productDetailUrl = page.url();
  await expect(page.getByRole("heading", { name: `Browser Active Trail Shoe ${suffix}` })).toBeVisible();
  await expect(page.getByText("Normalized fields")).toBeVisible();
  await expect(page.getByText("Import provenance")).toBeVisible();
  await expect(page.getByText("Original source values")).toBeVisible();
  await expect(page.getByText("m4_supplier_v1")).toBeVisible();
  await expect(page.getByText(`MPN-M4-BROWSER-ACTIVE-${suffix}`).first()).toBeVisible();
  await expect(page.locator("body")).not.toHaveCSS("overflow-x", "scroll");
  await testInfo.attach(`product-detail-${testInfo.project.name}`, {
    body: await page.screenshot({ fullPage: true }),
    contentType: "image/png",
  });
  await page.getByRole("link", { name: "Back to products" }).click();
  await expect(page).toHaveURL(productListUrl);
  await page.goBack();
  await expect(page).toHaveURL(productDetailUrl);

  await page.getByRole("button", { name: /Sign out/ }).click();
  await expect(page).toHaveURL(/\/sign-in$/);
  await page.getByLabel("Email").fill("eli.ops@acme.example");
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).not.toHaveURL(/\/sign-in/);
  await page.goto(productDetailUrl);
  await expect(page.getByRole("heading", { name: "Supplier product unavailable" })).toBeVisible();
  await expect(page.getByText("This supplier product is not available in the active tenant.")).toBeVisible();
  await expect(page.getByText(`SKU-M4-BROWSER-ACTIVE-${suffix}`, { exact: true })).not.toBeVisible();
  await testInfo.attach(`product-foreign-not-found-${testInfo.project.name}`, {
    body: await page.screenshot({ fullPage: true }),
    contentType: "image/png",
  });
});
