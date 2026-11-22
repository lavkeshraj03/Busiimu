const assert = require("node:assert/strict");
const { randomUUID } = require("node:crypto");
const { chromium } = require("playwright");

// Run only against a disposable database with POS and a chart of accounts installed.
// This check leaves a test order and register session for inspection.
async function main() {
  const origin = process.env.BUSIIMU_ERP_TEST_ORIGIN ?? "http://127.0.0.1:8070";
  const password = process.env.BUSIIMU_ERP_INITIAL_PASSWORD;
  assert.ok(password, "Set the disposable ERP administrator password");
  const browser = await chromium.launch();
  try {
    const context = await browser.newContext({ viewport: { width: 1360, height: 900 } });
    const page = await context.newPage();
    page.setDefaultTimeout(25000);
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));

    await page.goto(origin + "/web/login");
    await page.getByLabel("Email or username").fill("admin");
    await page.locator("input#password").fill(password);
    await page.getByRole("button", { name: "Log in", exact: true }).click();
    await page.getByRole("heading", { name: "Workspace apps", exact: true }).waitFor();

    async function model(name, method, args, kwargs = {}) {
      const response = await context.request.post(origin + "/web/dataset/call_kw/" + name + "/" + method, {
        data: { jsonrpc: "2.0", method: "call", params: { model: name, method, args, kwargs } },
      });
      const payload = await response.json();
      assert.ok(!payload.error, payload.error?.data?.message);
      return payload.result;
    }

    const suffix = randomUUID().slice(0, 6);
    const registerName = "Test Register " + suffix;
    const productName = "Test Product " + suffix;
    const journal = await model("account.journal", "create", [{
      name: "Test Cash " + suffix, code: suffix.slice(0, 5).toUpperCase(), type: "cash",
    }]);
    const cashName = "Test Cash " + suffix;
    const paymentMethod = await model("pos.payment.method", "create", [{ name: cashName, journal_id: journal }]);
    const register = await model("pos.config", "create", [{
      name: registerName, iface_print_auto: false, payment_method_ids: [[6, 0, [paymentMethod]]],
    }]);
    await model("product.product", "create", [{
      name: productName, type: "service", available_in_pos: true, list_price: 12, taxes_id: [[5, 0, 0]],
    }]);
    await page.goto(origin + "/busiimu/point-of-sale");
    const dashboard = page.locator(".busiimu-register-dashboard");
    const card = dashboard.locator(".o_kanban_record").filter({ hasText: registerName });
    await card.locator(".busiimu-register-icon").waitFor();
    await card.getByRole("button", { name: "Open Register", exact: true }).click();
    await page.waitForURL((url) => url.pathname.startsWith("/pos/ui/"));
    assert.equal(await page.title(), "Busiimu Point of Sale");
    await page.locator("body.busiimu-pos").waitFor();
    const signInRegister = page.locator(".open-register-btn");
    const products = page.getByRole("heading", { name: "Products", exact: true });
    await signInRegister.or(products).first().waitFor();
    if (await signInRegister.isVisible()) await signInRegister.click();
    await products.waitFor();
    const opener = page.getByRole("dialog").getByRole("button", { name: "Open Register", exact: true });
    await opener.click();
    await page.locator(".busiimu-pos-brand img").waitFor();
    assert.equal(await page.locator(".pos-topheader").evaluate((el) => getComputedStyle(el).backgroundColor), "rgb(8, 30, 58)");
    const cssAssets = await page.locator('link[rel="stylesheet"][href*="assets"]').evaluateAll(links => links.map(link => link.href));
    assert.ok(cssAssets.length);
    for (const href of cssAssets) {
      const response = await context.request.get(href);
      assert.ok(response.ok());
      assert.doesNotMatch(await response.text(), /css_error_message\s*\{/);
    }
    await page.locator(".product-list .product").filter({ hasText: productName }).first().click();
    await page.getByRole("button", { name: "Payment", exact: true }).click();
    await page.getByRole("heading", { name: "Amount due", exact: true }).waitFor();
    const cash = page.locator(".paymentmethods .paymentmethod").filter({ hasText: cashName });
    await cash.click();
    await page.getByRole("button", { name: "Validate", exact: true }).click();
    await page.getByText("Payment Successful", { exact: true }).waitFor();
    assert.equal(await page.locator(".footer-powered-by").innerText(), "Powered by Busiimu");
    const receiptLogo = page.locator(".pos-receipt-logo");
    const logoRatio = await receiptLogo.evaluate(async (image) => {
      await image.decode();
      return image.naturalWidth / image.naturalHeight;
    });
    const [{ company_id: company }] = await model("pos.config", "read", [[register]], { fields: ["company_id"] });
    const [{ uses_default_logo: defaultLogo }] = await model("res.company", "read", [[company[0]]], {
      fields: ["uses_default_logo"],
    });
    if (defaultLogo) assert.ok(logoRatio > 4);
    const orders = await model("pos.order", "search_read", [[["config_id", "=", register]]], {
      fields: ["state", "amount_total", "amount_paid"],
    });
    assert.equal(orders.length, 1);
    assert.ok(["paid", "done", "invoiced"].includes(orders[0].state));
    assert.equal(orders[0].amount_total, 12);
    assert.equal(orders[0].amount_paid, 12);
    await page.locator(".orders-button").click();
    await page.locator(".ticket-screen").waitFor();
    const [displayConfig] = await model("pos.config", "read", [[register]], { fields: ["access_token"] });
    const customer = await browser.newPage();
    const display = new URL(`/pos_customer_display/${register}/${randomUUID()}`, origin);
    assert.equal((await customer.request.get(display.href)).status(), 404);
    display.searchParams.set("access_token", displayConfig.access_token);
    await customer.goto(display.href);
    assert.equal(await customer.title(), "Busiimu Customer Display");
    await customer.locator(".busiimu-display-brand img").waitFor();
    if (defaultLogo) {
      assert.equal(await customer.locator(".o_customer_display_logo img").getAttribute("src"),
        "/busiimu_brand/static/img/wordmark.png");
    }
    await customer.goto(origin + "/pos/ticket");
    const ticket = customer.locator(".busiimu-pos-ticket");
    await ticket.getByRole("heading", { name: "Invoice Request", exact: true }).waitFor();
    assert.equal(await ticket.locator('input[name="csrf_token"]').count(), 1);

    const mobile = await browser.newContext({
      viewport: { width: 390, height: 844 },
      storageState: await context.storageState(),
    });
    await mobile.addCookies([{ name: "pos_color_scheme", value: "dark", url: origin }]);
    const registerMobile = await mobile.newPage();
    await registerMobile.goto(`${origin}/pos/ui/${register}`);
    await registerMobile.locator("body.busiimu-pos-dark").waitFor();
    await registerMobile.locator(".pos-topheader").waitFor();
    assert.equal(await registerMobile.evaluate(() => document.documentElement.scrollWidth), 390);
    assert.deepEqual(errors, []);
    console.log("Busiimu POS checkout, receipts, order history, customer display, and mobile dark mode passed.");
  } finally {
    await browser.close();
  }
}

main().catch((error) => {
  console.error(error.stack ?? error.message);
  process.exitCode = 1;
});
