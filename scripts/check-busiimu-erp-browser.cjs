const assert = require("node:assert/strict");
const { chromium } = require("playwright");

async function main() {
  const origin = process.env.BUSIIMU_ERP_TEST_ORIGIN ?? "http://127.0.0.1:8069";
  const browser = await chromium.launch();
  try {
    const context = await browser.newContext({ viewport: { width: 1360, height: 900 } });
    const page = await context.newPage();
    page.setDefaultTimeout(60_000);
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    await page.goto(`${origin}/web/login`);
    await page.getByRole("heading", { name: "Sign in" }).waitFor();
    assert.equal(await page.title(), "Busiimu");
    await page.getByLabel("Email or username").fill("admin");
    await page.locator("input#password").fill(process.env.BUSIIMU_ERP_INITIAL_PASSWORD);
    await page.getByRole("button", { name: "Log in", exact: true }).click();
    await page.waitForURL(`${origin}/busiimu`);
    await page.getByRole("heading", { name: "Workspace apps" }).waitFor();
    const search = page.getByRole("searchbox", { name: "Find an app" });
    await search.fill("No such application");
    await page.getByRole("status").getByText("No apps match your search.").waitFor();
    await search.clear();
    await page.locator(".busiimu-navbar-logo img").waitFor();
    await page.locator(".o_user_menu .dropdown-toggle").click();
    await page.getByText("My Preferences", { exact: true }).waitFor();
    assert.equal(await page.getByText("My Odoo.com Account", { exact: true }).count(), 0);
    await page.locator(".o_user_menu .dropdown-toggle").click();

    await page.locator(".busiimu-app-card").filter({ hasText: /^Settings$/ }).click();
    await page.getByRole("heading", { name: /^Busiimu 19/ }).waitFor();
    assert.equal(await page.getByRole("heading", { name: /Odoo/ }).count(), 0);
    const attribution = page.getByRole("link", { name: "Odoo S.A." });
    assert.equal(await attribution.count(), 0);
    await page.getByText("Upstream software and license", { exact: true }).click();
    await attribution.waitFor();
    await page.getByRole("link", { name: "Workspace apps", exact: true }).click();
    await page.waitForURL(`${origin}/busiimu`);
    const sales = page.locator(".busiimu-app-card").filter({ hasText: /^Sales$/ });
    await sales.click();
    await page.locator(".o_menu_brand").filter({ hasText: /^Sales$/ }).waitFor();
    assert.match(await page.title(), /Busiimu/);
    await page.waitForURL(`${origin}/busiimu/**`);
    const salesURL = page.url();
    await page.reload();
    await page.locator(".o_menu_brand").filter({ hasText: /^Sales$/ }).waitFor();
    const legacySalesURL = new URL(salesURL);
    legacySalesURL.pathname = legacySalesURL.pathname.replace(/^\/busiimu/, "/odoo");
    await page.goto(legacySalesURL.href);
    assert.equal(page.url(), salesURL);
    await page.getByRole("link", { name: "Workspace home" }).click();
    await page.waitForURL(`${origin}/busiimu`);
    await page.getByRole("heading", { name: "Workspace apps" }).waitFor();
    await page.locator(".busiimu-app-card").filter({ hasText: /^Sales$/ }).click();
    await page.waitForURL(`${origin}/busiimu/**`);
    await page.goBack();
    await page.getByRole("heading", { name: "Workspace apps" }).waitFor();

    await page.locator(".busiimu-app-card").filter({ hasText: /^Contacts$/ }).click();
    await page.locator(".o_menu_brand").filter({ hasText: /^Contacts$/ }).waitFor();
    const recordRow = page.locator(".o_kanban_record:not(.o_kanban_ghost), .o_data_row .o_data_cell").first();
    await recordRow.click();
    await page.locator(".o_form_view").waitFor();
    await page.waitForURL(/\/busiimu\/[^?]+\/\d+(?:\?|$)/);
    const recordURL = page.url();
    await page.reload();
    await page.locator(".o_form_view").waitFor();
    assert.equal(page.url(), recordURL);
    const bodyColor = await page.locator(".o_web_client").evaluate((node) => getComputedStyle(node).color);
    assert.equal(bodyColor, "rgb(23, 46, 70)");

    const worker = await context.request.get(`${origin}/web/service-worker.js`);
    assert.equal(worker.headers()["service-worker-allowed"], "/busiimu");

    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto(`${origin}/busiimu`);
    await page.locator(".busiimu-navbar-logo img").waitFor();
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 390);
    assert.deepEqual(errors, []);
  } finally {
    await browser.close();
  }
  console.log("Desktop and mobile branding and real app navigation passed.");
}

main().catch((error) => {
  process.exitCode = 1;
  console.error(error.message);
});
