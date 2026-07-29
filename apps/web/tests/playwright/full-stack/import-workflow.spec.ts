import { expect, test } from "@playwright/test";


const password = process.env.COMMERCE_AI_E2E_PASSWORD ?? "local-only-test-password";

test("customer signs in and observes successful and failed asynchronous imports", async ({ page }, testInfo) => {
  await page.goto("/imports");
  await expect(page).toHaveURL(/\/sign-in\?returnTo=/);
  await page.getByLabel("Email").fill("nora.manager@northstar.example");
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/imports/);
  await expect(page.getByRole("heading", { name: "Supplier Imports" })).toBeVisible();

  const suffix = `${testInfo.project.name}-${Date.now()}`.toUpperCase();
  const sourceName = `M4 Source ${suffix}`;
  await page.getByPlaceholder("New source name").fill(sourceName);
  await page.getByRole("button", { name: "Create source" }).click();
  await expect(page.getByLabel("Catalog source")).toHaveValue(/catalog_source_/);

  const validFixture = [
    "supplier_sku,title,brand,category,price,currency,gtin,mpn,availability_status",
    `SKU-M4-ACTIVE-${suffix},M4 Active Trail Shoe ${suffix},Northstar,Footwear,89.99,USD,1234567890123,MPN-M4-ACTIVE-${suffix},active`,
    `SKU-M4-INACTIVE-${suffix},M4 Inactive Trail Shoe ${suffix},Northstar,Footwear,79.99,USD,1234567890124,MPN-M4-INACTIVE-${suffix},inactive`,
    `SKU-M4-UNKNOWN-${suffix},M4 Unknown Trail Shoe ${suffix},Northstar,Footwear,69.99,USD,1234567890125,MPN-M4-UNKNOWN-${suffix},`,
  ].join("\n");
  const validFilename = `manual-valid-catalog-import-${testInfo.project.name}.csv`;
  await page.getByLabel("Catalog file").setInputFiles({
    buffer: Buffer.from(validFixture),
    mimeType: "text/csv",
    name: validFilename,
  });
  await page.getByRole("button", { name: "Upload" }).click();
  await expect(page).toHaveURL(/importId=import_/);
  await expect(page.getByRole("heading", { name: validFilename })).toBeVisible();
  const validPanel = page.locator("section").filter({ has: page.getByRole("heading", { name: validFilename }) });
  await expect(validPanel.getByText(/queued|processing|completed/, { exact: true })).toBeVisible();
  await expect(validPanel.getByText("completed", { exact: true })).toBeVisible({ timeout: 45_000 });
  await expect(validPanel.getByText("3 accepted, 0 rejected", { exact: true })).toBeVisible();
  await expect(validPanel.getByText(`SKU-M4-ACTIVE-${suffix}`, { exact: true })).toBeVisible();
  await expect(validPanel.getByText(`SKU-M4-INACTIVE-${suffix}`, { exact: true })).toBeVisible();
  await expect(validPanel.getByText(`SKU-M4-UNKNOWN-${suffix}`, { exact: true })).toBeVisible();
  await expect(validPanel.getByText("active", { exact: true }).first()).toBeVisible();
  await expect(validPanel.getByText("inactive", { exact: true }).first()).toBeVisible();
  await expect(validPanel.getByText("unknown", { exact: true }).first()).toBeVisible();

  await page.getByLabel("Catalog file").setInputFiles({
    buffer: Buffer.from(validFixture),
    mimeType: "text/csv",
    name: validFilename,
  });
  await page.getByRole("button", { name: "Upload" }).click();
  await expect(page.getByText("This catalog was already imported. Showing the existing import.", { exact: true })).toBeVisible();
  await expect(validPanel.getByRole("heading", { name: validFilename })).toBeVisible();
  await expect(validPanel.getByText("completed", { exact: true })).toBeVisible();
  await expect(page.getByText("The catalog could not be uploaded because the API is unavailable.", { exact: true })).not.toBeVisible();

  const provenancePanel = page.locator("section").filter({
    has: page.getByRole("heading", { name: "Provenance" }),
  });
  await expect(provenancePanel.getByText(sourceName, { exact: true })).toBeVisible();
  for (const panel of [validPanel, provenancePanel]) {
    const widths = await panel.evaluate((element) => ({
      clientWidth: element.clientWidth,
      right: element.getBoundingClientRect().right,
      scrollWidth: element.scrollWidth,
      viewportWidth: window.innerWidth,
    }));
    expect(widths.scrollWidth).toBeLessThanOrEqual(widths.clientWidth);
    expect(widths.right).toBeLessThanOrEqual(widths.viewportWidth);
  }
  await testInfo.attach(`completed-${testInfo.project.name}`, {
    body: await page.screenshot({ fullPage: true }),
    contentType: "image/png",
  });

  for (let refreshCycle = 0; refreshCycle < 2; refreshCycle += 1) {
    const refreshResponse = page.waitForResponse(
      (response) => response.url().includes(`/imports/`) && response.request().method() === "GET",
    );
    await page.getByRole("button", { name: "Refresh" }).click();
    await expect(page.getByRole("heading", { name: validFilename })).toBeVisible();
    await refreshResponse;
    await expect(page.getByRole("heading", { name: validFilename })).toBeVisible();
  }

  const failedFixture = [
    "supplier_sku,title,brand,category,price,currency,gtin,mpn,availability_status",
    `SKU-M4-FAILED-${suffix},M4 Failed Trail Shoe ${suffix},Northstar,Footwear,89.99,USD,1234567890999,MPN-M4-FAILED-${suffix},retired`,
  ].join("\n");
  const failedFilename = `manual-failed-catalog-import-${testInfo.project.name}.csv`;
  await page.getByLabel("Catalog file").setInputFiles({
    buffer: Buffer.from(failedFixture),
    mimeType: "text/csv",
    name: failedFilename,
  });
  await page.getByRole("button", { name: "Upload" }).click();
  await expect(page.getByRole("heading", { name: failedFilename })).toBeVisible();
  const failedPanel = page.locator("section").filter({ has: page.getByRole("heading", { name: failedFilename }) });
  await expect(failedPanel.getByText("failed", { exact: true })).toBeVisible({ timeout: 45_000 });
  await expect(failedPanel.getByRole("heading", { name: "Rejected rows" })).toBeVisible();
  await expect(failedPanel.getByText(/unsupported_availability_status/)).toBeVisible();
  await expect(failedPanel.getByText(/row:1/)).toBeVisible();

  const selectedUrl = page.url();
  await page.reload();
  await expect(page).toHaveURL(selectedUrl);
  await expect(page.getByRole("heading", { name: failedFilename })).toBeVisible();
  await expect(page.getByText("failed", { exact: true })).toBeVisible();
  await expect(page.locator("body")).not.toHaveCSS("overflow-x", "scroll");
  await testInfo.attach(`failed-${testInfo.project.name}`, {
    body: await page.screenshot({ fullPage: true }),
    contentType: "image/png",
  });

  await page.getByRole("button", { name: /Sign out/ }).click();
  await expect(page).toHaveURL(/\/sign-in$/);
});
