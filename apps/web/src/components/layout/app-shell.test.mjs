import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const appShell = await readFile(new URL("./AppShell.tsx", import.meta.url), "utf8");
const navigation = await readFile(new URL("./navigation.ts", import.meta.url), "utf8");
const adapter = await readFile(new URL("./demo-session-adapter.ts", import.meta.url), "utf8");
const rootLayout = await readFile(new URL("../../app/layout.tsx", import.meta.url), "utf8");
const rootPage = await readFile(new URL("../../app/page.tsx", import.meta.url), "utf8");
const authenticatedShell = await readFile(
  new URL("../../features/auth/components/AuthenticatedShellBoundary.tsx", import.meta.url),
  "utf8",
);

test("app shell navigation includes all M2 authenticated destinations", () => {
  for (const destination of [
    "/dashboard",
    "/imports",
    "/products",
    "/search",
    "/review",
    "/evaluation",
    "/audit",
    "/settings",
  ]) {
    assert.match(navigation, new RegExp(`href: "${destination}"`));
  }

  assert.match(navigation, /Review Queue/);
});

test("app shell renders tenant and role context from the session prop", () => {
  assert.match(appShell, /session\.activeTenant\.name/);
  assert.match(appShell, /roleLabel\[session\.role\]/);
  assert.match(appShell, /session\.actor\.name/);
  assert.doesNotMatch(appShell, /allowedCapabilities\.includes/);
});

test("mobile navigation exposes an accessible drawer control", () => {
  assert.match(appShell, /aria-label="Open navigation"/);
  assert.match(appShell, /<Drawer/);
  assert.match(appShell, /aria-label="Primary"/);
  assert.match(appShell, /onNavigate/);
  assert.match(appShell, /min-h-14/);
  assert.match(appShell, /session\.activeTenant\.name/);
});

test("shell redirects failed auth restoration to the public sign-in route", () => {
  assert.match(authenticatedShell, /getSession\(\)/);
  assert.match(authenticatedShell, /kind: "authenticated"/);
  assert.match(authenticatedShell, /kind: "signed_out"/);
  assert.match(authenticatedShell, /router\.replace\(`\/sign-in\?returnTo=/);
  assert.doesNotMatch(authenticatedShell, /process\.env\.NODE_ENV/);
  assert.doesNotMatch(authenticatedShell, /kind: "demo"/);
});

test("shell demo adapter is the only layout boundary importing demo data", () => {
  assert.match(adapter, /getDemoDashboardSummary/);
  assert.match(adapter, /DemoSessionView/);
  assert.doesNotMatch(appShell, /@\/features\/demo-data/);
});

test("shell does not present unfinished controls as product functionality", () => {
  assert.doesNotMatch(appShell, /search placeholder|user menu placeholder|Prototype empty|Queued for M3/i);
  assert.doesNotMatch(navigation, /prototypeState/);
});

test("root layout tolerates extension-added body attributes without suppressing app content", () => {
  assert.match(rootLayout, /<body suppressHydrationWarning>/);
  assert.doesNotMatch(rootLayout, /<html[^>]*suppressHydrationWarning/);
});

test("root route opens the application shell instead of the retired M1 scaffold", () => {
  assert.match(rootPage, /redirect\(["']\/dashboard["']\)/);
  assert.doesNotMatch(rootPage, /M1 Technical Foundation|Frontend skeleton/);
});
