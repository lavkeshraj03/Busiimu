const assert = require("node:assert/strict");
const { chromium } = require("playwright");

async function main() {
  const origin = process.env.BUSIIMU_ERP_TEST_ORIGIN ?? "http://127.0.0.1:8069";
  const browser = await chromium.launch();
  try {
    const context = await browser.newContext({ viewport: { width: 1360, height: 900 } });
    const page = await context.newPage();
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    await page.goto(`${origin}/web/login`);
    await page.getByRole("heading", { name: "Sign in" }).waitFor();
    assert.equal(await page.title(), "Busiimu");
    await context.request.post(`${origin}/web/session/authenticate`, {
      data: {
        jsonrpc: "2.0",
        method: "call",
        params: {
          db: "busiimu",
          login: "admin",
          password: process.env.BUSIIMU_ERP_INITIAL_PASSWORD,
        },
      },
    });
    await page.goto(`${origin}/odoo`);
    await page.locator(".busiimu-navbar-logo img").waitFor();
    await page.getByRole("button", { name: "Apps", exact: true }).click();
    const sales = page.locator(".busiimu-app-option").filter({ hasText: /^Sales$/ });
    await sales.click();
    await page.locator(".o_menu_brand").getByText("Sales").waitFor();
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
