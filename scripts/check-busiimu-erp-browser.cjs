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
    await page.waitForURL(`${origin}/busiimu`, { waitUntil: "domcontentloaded" });
    await page.getByRole("heading", { name: "Workspace apps" }).waitFor();
    const search = page.getByRole("searchbox", { name: "Find an app" });
    await search.fill("No such application");
    await page.getByRole("status").getByText("No apps match your search.").waitFor();
    await search.clear();
    await page.locator(".busiimu-navbar-logo img").waitFor();
    const cssColor = (locator, property) => locator.evaluate(
      (node, name) => getComputedStyle(node).getPropertyValue(name), property
    );
    assert.equal(await cssColor(page.locator(".o_main_navbar"), "background-color"), "rgb(8, 30, 58)");
    const styles = await page.locator('link[rel="stylesheet"][href*="/web/assets/"]').evaluateAll(
      (links) => links.map((link) => link.href)
    );
    assert.ok(styles.length, "Expected compiled workspace styles");
    const legacyColors = /#(?:704b66|71629e|714b67|71639e)\b|rgba?\(\s*(?:112[, ]+75[, ]+102|113[, ]+98[, ]+158|113[, ]+75[, ]+103|113[, ]+99[, ]+158)\b/i;
    for (const href of styles) {
      const asset = await context.request.get(href);
      assert.ok(asset.ok(), `Could not read ${href}`);
      const stylesheet = await asset.text();
      assert.doesNotMatch(stylesheet, /css_error_message\s*\{/i, `Stylesheet compilation failed in ${href}`);
      assert.doesNotMatch(stylesheet, legacyColors, `Legacy theme color in ${href}`);
    }
    const workspaceScript = await page.locator('script[src*="/web/assets/"][src*="web.assets_web.min.js"]')
      .first().getAttribute("src");
    const compiledScript = await context.request.get(new URL(workspaceScript, origin).href);
    assert.ok(compiledScript.ok());
    assert.doesNotMatch(await compiledScript.text(), /#714b67\b/i);
    const offlineResponse = await context.request.get(`${origin}/busiimu/offline`);
    assert.ok(offlineResponse.ok());
    assert.doesNotMatch(await offlineResponse.text(), legacyColors);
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
    await page.waitForURL(`${origin}/busiimu`, { waitUntil: "domcontentloaded" });
    const sales = page.locator(".busiimu-app-card").filter({ hasText: /^Sales$/ });
    await sales.click();
    await page.locator(".o_menu_brand").filter({ hasText: /^Sales$/ }).waitFor();
    assert.match(await page.title(), /Busiimu/);
    await page.waitForURL(`${origin}/busiimu/**`);
    const salesURL = page.url();
    const rail = page.getByRole("navigation", { name: "Workspace navigation" });
    const salesIcon = rail.getByRole("button", { name: "Sales", exact: true });
    assert.equal(await salesIcon.getAttribute("aria-current"), "true");
    const salesHeader = page.locator(".o_list_table thead th").first();
    await salesHeader.waitFor();
    assert.equal(await cssColor(salesHeader, "background-color"), "rgb(227, 235, 244)");
    await page.reload();
    await page.locator(".o_menu_brand").filter({ hasText: /^Sales$/ }).waitFor();
    const legacySalesURL = new URL(salesURL);
    legacySalesURL.pathname = legacySalesURL.pathname.replace(/^\/busiimu/, "/odoo");
    await page.goto(legacySalesURL.href);
    assert.equal(page.url(), salesURL);
    await page.getByRole("link", { name: "Workspace home" }).click();
    await page.waitForURL(`${origin}/busiimu`, { waitUntil: "domcontentloaded" });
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

    const contactSheet = page.locator(".o_form_sheet");
    assert.ok(Number.parseFloat(await cssColor(contactSheet, "border-top-left-radius")) >= 12);
    for (const app of ["CRM", "Purchase", "Inventory", "Invoicing"]) {
      const icon = rail.getByRole("button", { name: app, exact: true });
      await icon.click();
      await page.locator(".o_menu_brand").filter({ hasText: new RegExp(`^${app}$`) }).waitFor();
      assert.equal(await icon.getAttribute("aria-current"), "true");
      await page.locator(".o_control_panel").waitFor();
    }

    for (const [app, surface] of [
      ["Calendar", ".o_calendar_container"],
      ["Discuss", ".o-mail-DiscussContent"],
      ["Dashboards", ".o_spreadsheet_dashboard_action"],
      ["Apps", ".o_kanban_view"],
    ]) {
      await rail.getByRole("button", { name: app, exact: true }).click();
      await page.locator(surface).first().waitFor();
    }

    const worker = await context.request.get(`${origin}/web/service-worker.js`);
    assert.equal(worker.headers()["service-worker-allowed"], "/busiimu");

    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto(`${origin}/busiimu`);
    await page.locator(".busiimu-navbar-logo img").waitFor();
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 390);
    await page.locator(".busiimu-app-card").filter({ hasText: /^Sales$/ }).click();
    await page.locator(".o_control_panel").waitFor();
    assert.equal(await rail.isVisible(), false);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 390);
    await page.locator(".o_main_navbar .o_menu_toggle").click();
    await page.locator(".o_app_menu_sidebar").waitFor();
    await page.getByRole("button", { name: "Close menu" }).click();
    await page.locator(".o_app_menu_sidebar").waitFor({ state: "hidden" });
    assert.deepEqual(errors, []);
  } finally {
    await browser.close();
  }
  console.log("Desktop and mobile branding and real app navigation passed.");
}

main().catch((error) => {
  process.exitCode = 1;
  console.error(error.stack ?? error.message);
});
