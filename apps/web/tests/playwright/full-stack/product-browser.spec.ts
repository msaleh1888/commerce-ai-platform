import { expect, test } from "@playwright/test";


const password = process.env.COMMERCE_AI_E2E_PASSWORD ?? "local-only-test-password";

test("customer browses imported supplier products and sees tenant-safe product evidence", async ({ page }, testInfo) => {
  test.setTimeout(120_000);
  const suffix = `${testInfo.project.name}-${Date.now()}`.toUpperCase();
  const filename = `manual-product-browser-${testInfo.project.name}.csv`;
  const csv = [
    "supplier_sku,title,brand,category,price,currency,gtin,manufacturer_part_number",
    `SKU-M4-BROWSER-${suffix}-1,Browser Trail Shoe ${suffix},Northstar,Footwear,89.99,USD,0001112223334,MPN-M4-BROWSER-${suffix}-1`,
    `SKU-M4-BROWSER-${suffix}-2,Browser Trail Pack ${suffix},Northstar,Packs,49.99,USD,0001112223335,MPN-M4-BROWSER-${suffix}-2`,
  ].join("\n");

  await page.goto("/products?limit=1");
  await expect(page).toHaveURL(/\/sign-in\?returnTo=/);
  await page.getByLabel("Email").fill("nora.manager@northstar.example");
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/products/);

  await page.goto("/imports");
  await page.getByLabel("Catalog file").setInputFiles({
    buffer: Buffer.from(csv),
    mimeType: "text/csv",
    name: filename,
  });
  await page.getByRole("button", { name: "Upload" }).click();
  await expect(page.getByRole("heading", { name: filename })).toBeVisible();
  const importPanel = page.locator("section").filter({ has: page.getByRole("heading", { name: filename }) });
  await expect(importPanel.getByText("completed", { exact: true })).toBeVisible({ timeout: 75_000 });

  await page.goto("/products?limit=1");
  await expect(page.getByRole("heading", { name: "Supplier products" })).toBeVisible();
  await expect(page.getByText("Accepted supplier-product rows for the active tenant.")).toBeVisible();
  await expect(page.getByText(`SKU-M4-BROWSER-${suffix}-2`, { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Next page" })).toBeVisible();
  await page.getByRole("button", { name: "Next page" }).click();
  await expect(page.getByText(`SKU-M4-BROWSER-${suffix}-1`, { exact: true })).toBeVisible();
  await expect(page).toHaveURL(/\/products\?cursor=.+&limit=1/);
  const productListUrl = page.url();

  const productLink = page.getByRole("link", { name: `Browser Trail Shoe ${suffix}` });
  const detailHref = await productLink.getAttribute("href");
  expect(detailHref).toMatch(/\/products\/supplier_product_/);
  await Promise.all([
    page.waitForURL(/\/products\/supplier_product_.+cursor=.+&limit=1/),
    productLink.click(),
  ]);
  const productDetailUrl = page.url();
  await expect(page.getByRole("heading", { name: `Browser Trail Shoe ${suffix}` })).toBeVisible();
  await expect(page.getByText("Normalized fields")).toBeVisible();
  await expect(page.getByText("Import provenance")).toBeVisible();
  await expect(page.getByText("Original source values")).toBeVisible();
  await expect(page.getByText("m3_supplier_v1")).toBeVisible();
  await expect(page.getByText(`MPN-M4-BROWSER-${suffix}-1`).first()).toBeVisible();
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
  await expect(page.getByText(`SKU-M4-BROWSER-${suffix}-1`, { exact: true })).not.toBeVisible();
  await testInfo.attach(`product-foreign-not-found-${testInfo.project.name}`, {
    body: await page.screenshot({ fullPage: true }),
    contentType: "image/png",
  });
});
