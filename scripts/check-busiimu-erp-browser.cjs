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
    await page.waitForURL(`${origin}/odoo**`);
    await page.locator(".busiimu-navbar-logo img").waitFor();
    await page.locator(".o_user_menu .dropdown-toggle").click();
    await page.getByText("My Preferences", { exact: true }).waitFor();
    assert.equal(await page.getByText("My Odoo.com Account", { exact: true }).count(), 0);
    await page.locator(".o_user_menu .dropdown-toggle").click();

    await page.locator(".busiimu-apps-trigger").click();
    await page.locator(".busiimu-app-option").filter({ hasText: /^Settings$/ }).click();
    await page.getByRole("heading", { name: /^Busiimu 19/ }).waitFor();
    assert.equal(await page.getByRole("heading", { name: /Odoo/ }).count(), 0);
    const attribution = page.getByRole("link", { name: "Odoo S.A." });
    assert.equal(await attribution.count(), 0);
    await page.getByText("Upstream software and license", { exact: true }).click();
    await attribution.waitFor();
    await page.locator(".busiimu-apps-trigger").click();
    const sales = page.locator(".busiimu-app-option").filter({ hasText: /^Sales$/ });
    await sales.click();
    await page.locator(".o_menu_brand").filter({ hasText: /^Sales$/ }).waitFor();
    assert.match(await page.title(), /Busiimu/);

    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto(`${origin}/odoo`);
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
