import { expect, test, type Locator, type Page } from "@playwright/test";

const password = process.env.COMMERCE_AI_E2E_PASSWORD ?? "local-only-test-password";

function visibleText(page: Page, text: string) {
  return page.getByText(text, { exact: true }).filter({ visible: true });
}

function visibleTextPattern(page: Page, pattern: RegExp) {
  return page.getByText(pattern).filter({ visible: true });
}

async function signIn(page: Page, email: string) {
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).not.toHaveURL(/\/sign-in/);
}

async function navigateByShell(page: Page, name: string, url: RegExp) {
  const link = page.getByRole("link", { name });
  if (!(await link.isVisible().catch(() => false))) {
    await page.getByRole("button", { name: "Open navigation" }).click();
  }
  await page.getByRole("link", { name }).click();
  await expect(page).toHaveURL(url);
}

async function assertNoHorizontalOverflow(page: Page) {
  const dimensions = await page.locator("body").evaluate((body) => ({
    bodyScrollWidth: body.scrollWidth,
    documentScrollWidth: document.documentElement.scrollWidth,
    viewportWidth: window.innerWidth,
  }));
  expect(dimensions.bodyScrollWidth).toBeLessThanOrEqual(dimensions.viewportWidth);
  expect(dimensions.documentScrollWidth).toBeLessThanOrEqual(dimensions.viewportWidth);
}

async function collectImportStatusesUntil(panel: Locator, terminalStatus: string) {
  const observed = new Set<string>();
  await expect
    .poll(
      async () => {
        for (const status of ["queued", "processing", "partial", "completed", "failed"]) {
          if (await panel.getByText(status, { exact: true }).isVisible().catch(() => false)) observed.add(status);
        }
        return observed.has(terminalStatus);
      },
      { intervals: [250, 500, 750, 1_000, 1_500, 1_500, 1_500, 1_500], timeout: 15_000 },
    )
    .toBe(true);
  return observed;
}

test("M4 customer acceptance proves import lifecycle, product/search evidence, and tenant isolation", async ({
  page,
}, testInfo) => {
  test.setTimeout(150_000);

  const suffix = `${testInfo.project.name}-${Date.now()}`.toUpperCase();
  const sourceName = `M4 Acceptance Source ${suffix}`;
  const filename = `m4-acceptance-catalog-${testInfo.project.name}.csv`;
  const activeSku = `SKU-M4-E2E-ACTIVE-${suffix}`;
  const inactiveSku = `SKU-M4-E2E-INACTIVE-${suffix}`;
  const unknownSku = `SKU-M4-E2E-UNKNOWN-${suffix}`;
  const invalidSku = `SKU-M4-E2E-INVALID-${suffix}`;
  const activeTitle = `M4 Acceptance Active Trail Shoe ${suffix}`;
  const unknownTitle = `M4 Acceptance Unknown Trail Pack ${suffix}`;
  const csv = [
    "supplier_sku,title,brand,category,price,currency,gtin,manufacturer_part_number,availability_status",
    `${activeSku},${activeTitle},Northstar,Footwear,89.99,USD,0001112224441,MPN-M4-E2E-ACTIVE-${suffix},active`,
    `${inactiveSku},M4 Acceptance Inactive Trail Shoe ${suffix},Northstar,Footwear,79.99,USD,0001112224442,MPN-M4-E2E-INACTIVE-${suffix},inactive`,
    `${unknownSku},${unknownTitle},Northstar,Packs,49.99,USD,0001112224443,MPN-M4-E2E-UNKNOWN-${suffix},`,
    `${invalidSku},M4 Acceptance Invalid Trail Shoe ${suffix},Northstar,Footwear,59.99,USD,0001112224444,MPN-M4-E2E-INVALID-${suffix},retired`,
  ].join("\n");

  await page.goto("/imports");
  await expect(page).toHaveURL(/\/sign-in\?returnTo=/);
  await signIn(page, "nora.manager@northstar.example");
  await expect(page).toHaveURL(/\/imports/);
  await expect(page.getByRole("heading", { name: "Supplier Imports" })).toBeVisible();
  await expect(page.getByLabel("Catalog source")).toBeEnabled();

  await page.getByPlaceholder("New source name").fill(sourceName);
  await page.getByRole("button", { name: "Create source" }).click();
  await expect(page.getByLabel("Catalog source")).toHaveValue(/catalog_source_/);

  await page.getByLabel("Catalog file").setInputFiles({
    buffer: Buffer.from(csv),
    mimeType: "text/csv",
    name: filename,
  });
  await page.getByRole("button", { name: "Upload" }).click();
  await expect(page).toHaveURL(/importId=import_/);
  const importUrl = page.url();
  const importPanel = page.locator("section").filter({ has: page.getByRole("heading", { name: filename }) });
  await expect(importPanel).toBeVisible();
  const observedStatuses = await collectImportStatusesUntil(importPanel, "partial");
  await expect(importPanel.getByText("partial", { exact: true })).toBeVisible({ timeout: 75_000 });
  observedStatuses.add("partial");
  await expect(importPanel.getByText("3 accepted, 1 rejected", { exact: true })).toBeVisible();
  await expect(importPanel.getByText(activeSku, { exact: true })).toBeVisible();
  await expect(importPanel.getByText(inactiveSku, { exact: true })).toBeVisible();
  await expect(importPanel.getByText(unknownSku, { exact: true })).toBeVisible();
  await expect(importPanel.getByRole("heading", { name: "Rejected rows" })).toBeVisible();
  await expect(importPanel.getByText(/Row 4: unsupported_availability_status/)).toBeVisible();

  const provenancePanel = page.locator("section").filter({ has: page.getByRole("heading", { name: "Provenance" }) });
  await expect(provenancePanel.getByText(sourceName, { exact: true })).toBeVisible();
  await expect(provenancePanel.getByText("m4_supplier_v1", { exact: true })).toBeVisible();
  await expect(provenancePanel.getByText("Import artifact stored and processing queued.")).toBeVisible();
  await expect(provenancePanel.getByText("Import processing started.")).toBeVisible();
  for (let refreshCycle = 0; refreshCycle < 2; refreshCycle += 1) {
    const refreshResponse = page.waitForResponse(
      (response) => response.url().includes("/imports/") && response.request().method() === "GET",
    );
    await page.getByRole("button", { name: "Refresh" }).click();
    await expect(importPanel.getByText(activeSku, { exact: true })).toBeVisible();
    await refreshResponse;
    await expect(importPanel.getByText(activeSku, { exact: true })).toBeVisible();
    await expect(provenancePanel.getByText(sourceName, { exact: true })).toBeVisible();
  }
  await assertNoHorizontalOverflow(page);
  await testInfo.attach(`m4-import-${testInfo.project.name}`, {
    body: await page.screenshot({ fullPage: true }),
    contentType: "image/png",
  });

  await navigateByShell(page, "Products", /\/products/);
  await expect(page.getByRole("heading", { name: "Supplier products" })).toBeVisible();
  await expect(page.getByText(activeSku, { exact: true })).toBeVisible();
  await expect(page.getByText(unknownSku, { exact: true })).toBeVisible();
  await expect(page.getByText(inactiveSku, { exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "inactive" }).click();
  await expect(page.getByText(inactiveSku, { exact: true })).toBeVisible();
  await expect(page).toHaveURL(/lifecycleStatus=inactive/);

  const productLink = page.getByRole("link", { name: activeTitle });
  await Promise.all([page.waitForURL(/\/products\/supplier_product_/), productLink.click()]);
  const productDetailUrl = page.url();
  await expect(page.getByRole("heading", { name: activeTitle })).toBeVisible();
  await expect(page.getByText("Normalized fields")).toBeVisible();
  await expect(page.getByText("Import provenance")).toBeVisible();
  await expect(page.getByText("Original source values")).toBeVisible();
  await expect(page.getByText(sourceName, { exact: true })).toBeVisible();
  await expect(page.getByText(`MPN-M4-E2E-ACTIVE-${suffix}`).first()).toBeVisible();
  await assertNoHorizontalOverflow(page);

  await navigateByShell(page, "Search", /\/search/);
  await page.getByLabel("Product query").fill(`Acceptance ${suffix}`);
  await page.getByRole("button", { name: "Search" }).click();
  await expect(page.getByRole("heading", { name: `Results for Acceptance ${suffix}` })).toBeVisible();
  await expect(page.getByText("lexical_postgres_fts_v1")).toBeVisible();
  await expect(visibleText(page, activeSku).first()).toBeVisible();
  await expect(visibleText(page, unknownSku).first()).toBeVisible();
  await expect(visibleText(page, inactiveSku)).toHaveCount(0);
  await expect(visibleTextPattern(page, /Matched fields:/).first()).toBeVisible();
  await expect(visibleTextPattern(page, new RegExp(`Source: ${sourceName}`)).first()).toBeVisible();
  await page.getByLabel("inactive").check();
  await page.getByRole("button", { name: "Apply filters" }).click();
  await expect(visibleText(page, inactiveSku).first()).toBeVisible();
  await expect(page.getByText(/Lifecycle: .*inactive/)).toBeVisible();
  await assertNoHorizontalOverflow(page);
  await testInfo.attach(`m4-search-${testInfo.project.name}`, {
    body: await page.screenshot({ fullPage: true }),
    contentType: "image/png",
  });

  await page.getByRole("button", { name: /Sign out/ }).click();
  await expect(page).toHaveURL(/\/sign-in$/);
  await signIn(page, "eli.ops@acme.example");
  await page.goto(importUrl);
  await expect(page.getByRole("heading", { name: "Permission required" })).toBeVisible();
  await expect(page.getByText("catalog.import:read is required to inspect catalog imports.")).toBeVisible();
  await expect(page.getByText(sourceName, { exact: true })).toHaveCount(0);
  await expect(page.getByText(activeSku, { exact: true })).toHaveCount(0);

  await page.goto("/products?limit=50&lifecycleStatus=active&lifecycleStatus=unknown&lifecycleStatus=inactive");
  await expect(page.getByRole("heading", { name: "Supplier products" })).toBeVisible();
  await expect(page.getByText(activeSku, { exact: true })).toHaveCount(0);
  await page.goto(productDetailUrl);
  await expect(page.getByRole("heading", { name: "Supplier product unavailable" })).toBeVisible();
  await expect(page.getByText("This supplier product is not available in the active tenant.")).toBeVisible();

  await navigateByShell(page, "Search", /\/search/);
  await page.getByLabel("Product query").fill(`Acceptance ${suffix}`);
  await page.getByRole("button", { name: "Search" }).click();
  await expect(page.getByRole("heading", { name: `No results for Acceptance ${suffix}` })).toBeVisible();
  await expect(visibleText(page, activeSku)).toHaveCount(0);
  await assertNoHorizontalOverflow(page);
  await testInfo.attach(`m4-acme-isolation-${testInfo.project.name}`, {
    body: await page.screenshot({ fullPage: true }),
    contentType: "image/png",
  });
  expect([...observedStatuses]).toContain("partial");
});
