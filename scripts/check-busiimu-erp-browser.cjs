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
    const launcherHeading = page.getByRole("heading", { name: "Workspace apps", exact: true });
    const launcherIcons = page.locator(".busiimu-app-grid .busiimu-launcher-icon");
    assert.ok(parseFloat(await cssColor(launcherHeading, "font-size")) <= 22);
    assert.ok((await launcherIcons.first().boundingBox()).width <= 56);
    assert.ok((await page.locator(".busiimu-launcher-header").boundingBox()).height <= 60);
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
    await page.locator(".busiimu-account-identity").getByText("Busiimu account", { exact: true }).waitFor();
    assert.equal(await cssColor(page.locator(".busiimu-profile-trigger img"), "border-radius"), "50%");
    assert.equal(await page.getByText("My Odoo.com Account", { exact: true }).count(), 0);
    await page.locator(".o_user_menu .dropdown-toggle").click();

    await page.getByRole("img", { name: "Activities", exact: true }).click();
    await page.locator(".busiimu-header-menu .busiimu-menu-title").filter({ hasText: /^Activities$/ }).waitFor();
    await page.keyboard.press("Escape");
    await page.getByRole("img", { name: "Messages", exact: true }).click();
    await page.locator(".o-dropdown--menu .busiimu-menu-title").filter({ hasText: /^Messages$/ }).waitFor();
    await page.keyboard.press("Escape");

    await page.locator(".busiimu-launcher").getByRole("button", { name: "Settings", exact: true }).click();
    await page.getByRole("heading", { name: /^Busiimu 19/ }).waitFor();
    assert.equal(await page.getByRole("heading", { name: /Odoo/ }).count(), 0);
    const settings = page.getByRole("navigation", { name: "Settings categories" });
    await settings.getByRole("link", { name: "General Settings", exact: true }).waitFor();
    assert.equal(await page.locator(".settings_tab").count(), 0);
    await page.locator(".busiimu-settings-section").filter({ has: page.getByRole("heading", { name: "Users", exact: true }) }).waitFor();
    const usersHelp = page.locator('.busiimu-settings-section a.o_doc_link[href$="/applications/general/users.html"]');
    assert.equal(await usersHelp.getAttribute("href"), "https://www.busiimu.com/documentation/19.0/applications/general/users.html");
    assert.equal(await page.locator("#iap_portal").count(), 0);
    assert.equal(await page.getByText("Odoo IAP", { exact: true }).count(), 0);
    const about = page.getByRole("article", { name: /^Busiimu 19/ });
    assert.match(await about.innerText(), /Use Nila AI/);
    assert.doesNotMatch(await about.innerText(), /odoo|upstream/i);
    assert.equal(await about.getByRole("link", { name: "Open Nila AI" }).getAttribute("href"), "/busiimu/nila");
    assert.equal(await about.locator('a[href*="odoo.com"]').count(), 0);
    const settingsSearch = page.getByRole("searchbox");
    await settingsSearch.fill("Email Templates");
    await page.locator(".busiimu-settings-grid").getByText("Email Templates", { exact: true }).waitFor();
    assert.equal(await page.locator(".busiimu-settings-empty").isVisible(), false);
    await settingsSearch.fill("odoo");
    await page.locator(".busiimu-settings-empty").getByText("No settings found", { exact: true }).waitFor();
    await settingsSearch.clear();
    await page.getByRole("link", { name: "Workspace apps", exact: true }).click();
    await page.waitForURL(`${origin}/busiimu`, { waitUntil: "domcontentloaded" });
    const sales = page.locator(".busiimu-launcher").getByRole("button", { name: "Sales", exact: true });
    assert.equal(await sales.getAttribute("title"), "Sales");
    const salesLabel = sales.locator(".busiimu-launcher-name");
    assert.equal(await salesLabel.innerText(), "Sales");
    assert.ok((await salesLabel.boundingBox()).y > (await sales.locator("img").boundingBox()).y + 56);
    assert.equal(await cssColor(sales, "background-color"), "rgba(0, 0, 0, 0)");
    assert.equal(await cssColor(sales.locator("img"), "border-top-width"), "0px");
    await sales.click();
    await page.locator(".o_menu_brand").filter({ hasText: /^Sales$/ }).waitFor();
    assert.match(await page.title(), /Busiimu/);
    await page.waitForURL(`${origin}/busiimu/**`);
    const salesURL = page.url();
    const empty = page.locator(".busiimu-empty-view");
    await empty.waitFor();
    assert.equal(await page.locator(".o_view_sample_data").count(), 0);
    assert.equal(await empty.locator("a, iframe, video").count(), 0);
    assert.equal(await page.getByText(/Beat competitors with stunning quotations/i).count(), 0);
    await page.getByRole("button", { name: "Configuration", exact: true }).click();
    const sectionMenu = page.locator(".busiimu-section-menu");
    await sectionMenu.getByText("Configuration", { exact: true }).waitFor();
    await sectionMenu.getByText("Sales Teams", { exact: true }).click();
    await page.getByText("Sales Teams", { exact: true }).first().waitFor();
    await page.goto(salesURL, { waitUntil: "domcontentloaded" });
    const rail = page.getByRole("navigation", { name: "Workspace navigation" });
    const salesIcon = rail.getByRole("button", { name: "Sales", exact: true });
    await salesIcon.and(page.locator('[aria-current="true"]')).waitFor();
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
    await page.locator(".busiimu-launcher").getByRole("button", { name: "Sales", exact: true }).click();
    await page.waitForURL(`${origin}/busiimu/**`);
    await page.goBack();
    await page.getByRole("heading", { name: "Workspace apps" }).waitFor();

    await page.locator(".busiimu-launcher").getByRole("button", { name: "Contacts", exact: true }).click();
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
    for (const app of ["CRM", "Purchase", "Inventory", "Accounting"]) {
      const icon = rail.getByRole("button", { name: app, exact: true });
      await icon.click();
      await page.locator(".o_menu_brand").filter({ hasText: new RegExp(`^${app}$`) }).waitFor();
      assert.equal(await icon.getAttribute("aria-current"), "true");
      await page.locator(".o_control_panel").waitFor();
    }

    await page.getByRole("heading", { name: "Accounting overview", exact: true }).waitFor();
    await page.locator(".busiimu-journal-category").first().waitFor();
    for (const path of ["customer-invoices", "vendor-bills", "customer-payments", "entries"]) {
      await page.goto(`${origin}/busiimu/${path}`);
      await page.locator(".busiimu-finance-view.o_list_view").waitFor();
    }
    await page.goto(`${origin}/busiimu/customer-invoices`);
    await page.getByRole("button", { name: "New", exact: true }).click();
    await page.locator(".busiimu-finance-document").waitFor();
    await page.goto(`${origin}/busiimu/accounting`);
    await page.getByRole("heading", { name: "Accounting overview", exact: true }).waitFor();

    for (const [app, surface] of [
      ["Calendar", ".o_calendar_container"],
      ["Discuss", ".o-mail-DiscussContent"],
      ["Dashboards", ".o_spreadsheet_dashboard_action"],
      ["Apps", ".o_kanban_view"],
    ]) {
      await rail.getByRole("button", { name: app, exact: true }).click();
      await page.locator(surface).first().waitFor();
      if (app === "Discuss") {
        assert.equal(await page.getByText(/Odoo ?Bot/i).count(), 0);
        const navbar = page.locator(".o_main_navbar");
        const navBox = await navbar.boundingBox();
        const sections = navbar.locator(".o_menu_sections");
        for (const item of [
          sections.locator(".o_nav_entry").filter({ hasText: /^Discuss$/ }),
          sections.getByRole("button", { name: "Configuration", exact: true }),
        ]) {
          await item.hover();
          const box = await item.boundingBox();
          assert.ok(box.y - navBox.y >= 6 && navBox.y + navBox.height - box.y - box.height >= 6,
            "Menu highlights should have space above and below");
          assert.equal(await cssColor(item, "background-color"), "rgb(32, 57, 80)");
        }
      }
      if (app === "Dashboards") {
        const reports = page.locator(".o_spreadsheet_dashboard_search_panel");
        await reports.getByRole("heading", { name: "Reports", exact: true }).waitFor();
        await reports.locator("li[data-name='Sales']").click();
        const reportHeader = page.locator(".busiimu-dashboard-heading");
        await reportHeader.getByRole("heading", { name: "Sales", exact: true }).waitFor();
        await page.locator(".busiimu-dashboard-layout .o-figure canvas").first().waitFor();
        if (await page.locator(".o-sample-dashboard").count()) {
          await reportHeader.getByText("Example data", { exact: true }).waitFor();
        }
        await reports.locator("li[data-name='Product']").click();
        await reportHeader.getByRole("heading", { name: "Product", exact: true }).waitFor();
        await reports.locator("li[data-name='Product'][aria-current='page']").waitFor();
      }
      if (app === "Apps") {
        const catalog = page.locator(".busiimu-catalog");
        const salesCard = catalog.locator(".busiimu-catalog-card").filter({
          has: page.getByRole("heading", { name: "Sales", exact: true }),
        });
        await salesCard.getByText("Installed", { exact: true }).waitFor();
        const salesIcon = await salesCard.locator("img.busiimu-catalog-icon").getAttribute("src");
        assert.equal(new URL(salesIcon, origin).pathname, "/busiimu_brand/static/img/apps/sale_management.svg");
        const catalogApps = await context.request.post(`${origin}/web/dataset/call_kw/ir.module.module/search_read`, {
          data: {
            jsonrpc: "2.0",
            method: "call",
            params: {
              model: "ir.module.module", method: "search_read",
              args: [[["application", "=", true]]], kwargs: { fields: ["name", "busiimu_icon_url"] },
            },
          },
        });
        const { result: modules } = await catalogApps.json();
        assert.ok(modules.length >= 54);
        assert.equal(new Set(modules.map((item) => item.busiimu_icon_url)).size, modules.length);
        for (const { name, busiimu_icon_url: icon } of modules) {
          const iconUrl = new URL(icon, origin);
          assert.equal(iconUrl.pathname, `/busiimu_brand/static/img/apps/${name}.svg`);
          assert.match(iconUrl.searchParams.get("v"), /^[0-9a-f]{12}$/);
          const asset = await context.request.get(origin + icon);
          assert.ok(asset.ok(), `Missing app logo for ${name}`);
          assert.match(asset.headers()["content-type"], /^image\/svg\+xml/);
        }
        assert.equal(await catalog.getByText("Learn More", { exact: true }).count(), 0);
        await page.locator(".o_menu_sections").getByRole("button", { name: "Apps", exact: true }).click();
        const appsMenu = page.locator(".busiimu-section-menu");
        await appsMenu.getByText("Main Apps", { exact: true }).waitFor();
        assert.equal(await appsMenu.getByText(/Theme Store|Third-Party Apps/).count(), 0);
        await page.keyboard.press("Escape");
        assert.equal(await cssColor(catalog.locator(".o_kanban_renderer"), "display"), "grid");
        const projectCard = catalog.locator(".busiimu-catalog-card").filter({
          has: page.getByRole("heading", { name: "Project", exact: true }),
        });
        await projectCard.getByRole("button", { name: "Activate", exact: true }).waitFor();
        await salesCard.getByText("Details", { exact: true }).click();
        const details = page.locator(".busiimu-app-details");
        await details.locator(".busiimu-app-details-meta").waitFor();
        assert.equal(await details.locator(".busiimu-app-details-icon img").getAttribute("src"), salesIcon);
        assert.doesNotMatch(await details.innerText(), /\bOdoo(?: S\.A\.)?\b/i);
        assert.equal(await details.locator('a[href*="odoo.com"]').count(), 0);
        await page.goto(`${origin}/busiimu/apps`);
        const licensedCard = catalog.locator(".busiimu-catalog-card").filter({
          has: page.getByRole("heading", { name: "Advanced Accounting", exact: true }),
        });
        await licensedCard.getByRole("button", { name: "Details" }).click();
        await details.getByText("License required", { exact: true }).waitFor();
        assert.doesNotMatch(await details.innerText(), /\bOdoo(?: S\.A\.)?\b/i);
        assert.equal(await details.locator('a[href*="odoo.com"]').count(), 0);
      }
    }

    const analystStatus = await context.request.get(`${origin}/busiimu/analyst/status`);
    assert.ok(analystStatus.ok());
    const analystConfig = await analystStatus.json();
    await page.setViewportSize({ width: 1360, height: 620 });
    await page.emulateMedia({ reducedMotion: "no-preference" });
    await rail.getByRole("button", { name: "Nila AI", exact: true }).click();
    const nila = page.locator(".busiimu-nila");
    const intro = nila.locator(".busiimu-nila-intro");
    const nilaScroll = nila.getByRole("region", { name: "Nila workspace" });
    assert.equal(await intro.evaluate((el) => getComputedStyle(el).animationName), "busiimu-nila-intro-out");
    await intro.waitFor({ state: "hidden" });
    await nila.getByRole("heading", { name: "Meet Nila", exact: true }).waitFor();
    assert.ok(await nila.locator(".busiimu-nila-hero-mark").evaluate((img) => img.decode().then(() => img.naturalWidth)));
    await nila.getByRole("button", { name: "Show sales this month", exact: true }).click();
    await nila.getByRole("button", { name: "Run command", exact: true }).click();
    await nila.getByRole("heading", { name: "Confirmed sales orders", exact: true }).waitFor();
    await nila.getByRole("textbox", { name: "What would you like to do?" }).fill("Create a CRM lead named Preview test");
    await nila.getByRole("button", { name: "Run command", exact: true }).click();
    await nila.getByRole("heading", { name: "Review operation", exact: true }).waitFor();
    await nilaScroll.hover();
    await page.mouse.wheel(0, 1400);
    await page.waitForFunction(() => document.querySelector(".busiimu-nila-scroll").scrollTop > 0);
    assert.equal(await nila.getByRole("button", { name: "Confirm creation" }).evaluate((button) => {
      return button.getBoundingClientRect().bottom <= window.innerHeight;
    }), true);
    await nila.getByRole("button", { name: "Cancel", exact: true }).click();
    await nila.getByRole("heading", { name: "Review operation", exact: true }).waitFor({ state: "hidden" });
    await rail.getByRole("button", { name: "CRM", exact: true }).click();
    await page.locator(".o_menu_sections").getByRole("button", { name: "Configuration", exact: true }).click();
    await page.getByText("Meta Lead Ads", { exact: true }).click();
    const meta = page.locator(".busiimu-meta-leads");
    await meta.getByRole("heading", { name: "Meta Lead Ads", exact: true }).waitFor();
    await meta.getByLabel("App ID", { exact: true }).fill("invalid");
    await meta.getByLabel("App Secret", { exact: true }).fill("not-a-real-secret");
    await meta.getByLabel("Page access token", { exact: true }).fill("fake-token");
    await meta.getByRole("button", { name: "Connect Page", exact: true }).click();
    await meta.getByRole("alert").getByText("Enter a Meta App ID, App Secret, and Page access token.").waitFor();
    assert.equal(await meta.getByLabel("App Secret", { exact: true }).inputValue(), "");
    assert.equal(await meta.getByLabel("Page access token", { exact: true }).inputValue(), "");
    await page.goto(`${origin}/busiimu/ask-busiimu`);
    const analyst = page.locator(".busiimu-analyst");
    await analyst.getByRole("heading", { name: "Ask Busiimu", exact: true }).waitFor();
    if (!analystConfig.enabled) {
      await analyst.getByText("The analyst demo is disabled for this workspace.").waitFor();
    } else if (!analystConfig.gemini_available) {
      await analyst.getByLabel("Question").selectOption("shipments");
      await analyst.getByRole("button", { name: "View report", exact: true }).click();
      await analyst.getByRole("heading", { name: "Source report", exact: true }).waitFor();
      assert.equal(await analyst.locator("tbody tr").count(), 7);
      assert.equal(await analyst.getByRole("heading", { name: "Gemini explanation" }).count(), 0);
    }

    const worker = await context.request.get(`${origin}/web/service-worker.js`);
    assert.equal(worker.headers()["service-worker-allowed"], "/busiimu");

    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto(`${origin}/busiimu`);
    await page.locator(".busiimu-navbar-logo img").waitFor();
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 390);
    assert.ok((await launcherIcons.first().boundingBox()).width <= 48);
    const dashboardLabel = page.locator(".busiimu-launcher")
      .getByRole("button", { name: "Dashboards", exact: true }).locator(".busiimu-launcher-name");
    assert.ok(await dashboardLabel.evaluate((label) => label.offsetHeight <= Math.ceil(parseFloat(getComputedStyle(label).lineHeight))));
    await page.locator(".busiimu-launcher").getByRole("button", { name: "Sales", exact: true }).click();
    await page.locator(".o_control_panel").waitFor();
    assert.equal(await rail.isVisible(), false);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 390);
    await page.locator(".o_main_navbar .o_menu_toggle").click();
    await page.locator(".o_app_menu_sidebar").waitFor();
    await page.getByRole("button", { name: "Close menu" }).click();
    await page.locator(".o_app_menu_sidebar").waitFor({ state: "hidden" });
    await page.getByRole("button", { name: "Toggle menu" }).click();
    await page.locator(".o_burger_menu").getByText("My Preferences", { exact: true }).waitFor();
    await page.locator(".o_burger_menu").getByRole("button", { name: "Close menu" }).click();
    await page.goto(`${origin}/busiimu`);
    await page.locator(".busiimu-launcher").getByRole("button", { name: "Settings", exact: true }).click();
    await page.getByRole("navigation", { name: "Settings categories" }).waitFor();
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 390);
    await page.goto(`${origin}/busiimu`);
    await page.locator(".busiimu-launcher").getByRole("button", { name: "Apps", exact: true }).click();
    await page.locator(".busiimu-catalog-card").first().waitFor();
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 390);
    await page.goto(`${origin}/busiimu`);
    await page.locator(".busiimu-launcher").getByRole("button", { name: "Dashboards", exact: true }).click();
    await page.locator(".busiimu-dashboard-heading h1").waitFor();
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 390);
    await page.addInitScript(() => {
      window.SpeechRecognition = class {
        get processLocally() {
          return this.local;
        }
        set processLocally(value) {
          this.local = value;
        }
        static async available(options) {
          if (!options.processLocally) throw new Error("Expected local recognition");
          return "available";
        }
        start() {
          if (!this.processLocally) throw new Error("Expected local recognition");
          queueMicrotask(() => {
            this.onresult({ results: [[{ transcript: "Show shipments last week" }]] });
            this.onend();
          });
        }
      };
    });
    await page.setViewportSize({ width: 390, height: 568 });
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.goto(`${origin}/busiimu`);
    const nilaApp = page.locator(".busiimu-launcher").getByRole("button", { name: "Nila AI", exact: true });
    assert.ok(await nilaApp.locator("img").evaluate((img) => img.decode().then(() => img.naturalWidth)));
    await nilaApp.click();
    assert.equal(await intro.evaluate((el) => getComputedStyle(el).display), "none");
    await nila.getByRole("heading", { name: "Meet Nila", exact: true }).waitFor();
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 390);
    await nila.getByRole("button", { name: "Dictate", exact: true }).click();
    await nila.getByText("Review your transcript, then run the command.").waitFor();
    assert.equal(await nila.getByRole("textbox").inputValue(), "Show shipments last week");
    assert.equal(await nila.getByRole("heading", { name: "Report results" }).count(), 0);
    await nila.getByRole("button", { name: "Run command", exact: true }).click();
    await nila.getByRole("heading", { name: "Completed shipments", exact: true }).waitFor();
    await nilaScroll.press("End");
    await page.waitForFunction(() => {
      const scroll = document.querySelector(".busiimu-nila-scroll");
      return scroll.scrollTop > 0 && scroll.scrollHeight - scroll.clientHeight - scroll.scrollTop <= 1;
    });
    assert.equal(await nila.getByRole("heading", { name: "Completed shipments", exact: true }).evaluate((heading) => {
      return heading.getBoundingClientRect().bottom <= window.innerHeight;
    }), true);
    assert.deepEqual(errors, []);

    const launchPage = await browser.newPage({ viewport: { width: 390, height: 844 } });
    const playerRoot = `${origin}/busiimu_brand/static/media`;
    const range = await launchPage.request.get(`${playerRoot}/busiimu-launch.mp4`, { headers: { Range: "bytes=0-1023" } });
    assert.equal(range.status(), 206);
    assert.match(range.headers()["content-type"], /^video\/mp4/);
    assert.equal((await range.body()).byteLength, 1024);
    await launchPage.goto(`${playerRoot}/launch.html`);
    const player = launchPage.locator("video");
    await player.evaluate(async (video) => {
      video.muted = true;
      await video.play();
    });
    await launchPage.waitForFunction(() => document.querySelector("video").currentTime > 0.4);
    assert.equal(await player.evaluate((video) => video.videoWidth), 1920);
    assert.ok(await player.evaluate((video) => video.duration >= 83 && video.duration < 84));
    const download = launchPage.waitForEvent("download");
    await launchPage.getByRole("link", { name: "Download MP4" }).click();
    assert.equal((await download).suggestedFilename(), "busiimu-launch.mp4");
  } finally {
    await browser.close();
  }
  console.log("Desktop and mobile branding and real app navigation passed.");
}

main().catch((error) => {
  process.exitCode = 1;
  console.error(error.stack ?? error.message);
});
