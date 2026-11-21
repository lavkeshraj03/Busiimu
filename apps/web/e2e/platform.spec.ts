import { test, expect, type Page, type BrowserContext } from "@playwright/test";
import { readFileSync } from "node:fs";
const password = "A browser journey password 2026";
async function proof(email: string, subject: string) {
  let token = "";
  await expect
    .poll(
      () => {
        const messages = readFileSync(process.env.TEST_MAIL_FILE!, "utf8")
          .split("\n")
          .filter(Boolean)
          .map((line) => JSON.parse(line));
        const message = messages
          .filter((m) => m.to === email && m.subject.includes(subject))
          .at(-1);
        token = message?.body.match(/#token=([A-Za-z0-9_-]+)/)?.[1] || "";
        return Boolean(token);
      },
      { timeout: 15000 },
    )
    .toBe(true);
  return token;
}
async function register(page: Page, email: string) {
  await page.goto("/register");
  await page.getByLabel("Email address").fill(email);
  await page.getByLabel("Password ·").fill(password);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByRole("status")).toContainText("verification email");
  await page.goto(`/verify-email#token=${await proof(email, "Verify")}`);
  await expect(page).toHaveURL(/\/verify-email$/);
  await page.getByRole("button", { name: "Verify email" }).click();
  await expect(page.getByRole("status")).toContainText("Completed");
  await login(page, email, password);
}
async function login(page: Page, email: string, value: string) {
  await page.goto("/login");
  await page.getByLabel("Email address").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(value);
  await page.getByRole("button", { name: "Sign in →" }).click();
  await expect(page).toHaveURL(/\/organizations$/);
}
async function create(page: Page, name: string) {
  await page.goto("/organizations/new");
  await page.getByLabel("Organization name").fill(name);
  await page.getByRole("button", { name: "Create organization" }).click();
  await expect(page).toHaveURL(/\/organizations\/[^/]+\/settings$/);
  return new URL(page.url()).pathname.split("/")[2];
}
async function request(
  context: BrowserContext,
  path: string,
  body?: unknown,
  method = "POST",
) {
  const csrf = await context.request.get("/api/v1/auth/csrf");
  const { csrf_token } = await csrf.json();
  return context.request.fetch(`/api/v1/${path}`, {
    method,
    headers: {
      Origin: process.env.BROWSER_BASE_URL!,
      "X-CSRF-Token": csrf_token,
      "Content-Type": "application/json",
      "Idempotency-Key": crypto.randomUUID(),
      "If-Match": '"1"',
    },
    data: body,
  });
}
async function previewModule(
  page: Page,
  action: string,
  fields?: () => Promise<void>,
) {
  await page.getByRole("button", { name: action, exact: true }).click();
  await fields?.();
  await page
    .getByRole("button", {
      name: `Preview ${action.toLowerCase()}`,
      exact: true,
    })
    .click();
  await expect(
    page.getByRole("heading", { name: `Review ${action.toLowerCase()}` }),
  ).toBeVisible();
}

async function confirmModule(page: Page, action: string, state: string) {
  await page
    .getByRole("button", {
      name: `Confirm ${action.toLowerCase()}`,
      exact: true,
    })
    .click();
  await expect(
    page.getByRole("status").filter({ hasText: "Operation completed" }),
  ).toContainText(state);
  await expect(
    page.getByText(`State: ${state}`, { exact: true }),
  ).toBeVisible();
}

async function createNote(page: Page, title: string, body: string) {
  await page.getByLabel("Title", { exact: true }).fill(title);
  await page.getByLabel("Body", { exact: true }).fill(body);
  await page.getByRole("button", { name: "Create note", exact: true }).click();
  await expect(page.getByRole("heading", { name: title })).toBeVisible();
}
test("public homepage filters the app catalog", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toContainText(
    "Run your business.",
  );
  await page.getByRole("button", { name: "Operations" }).click();
  await expect(page.getByRole("heading", { name: "Accounting" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "CRM" })).toHaveCount(0);
  await page.getByRole("button", { name: "All apps" }).click();
  await expect(page.getByRole("heading", { name: "CRM" })).toBeVisible();
  await page.getByRole("link", { name: "Get started" }).click();
  await expect(page).toHaveURL(/\/register$/);
});

test("verified accounts, two organizations, invitations, stale membership, audit and password reset", async ({
  browser,
}) => {
  const a = await browser.newContext();
  const b = await browser.newContext();
  a.setDefaultTimeout(10000);
  b.setDefaultTimeout(10000);
  const owner = await a.newPage();
  const member = await b.newPage();
  const id = crypto.randomUUID().slice(0, 8);
  const ownerEmail = `owner-${id}@example.com`;
  const memberEmail = `member-${id}@example.com`;
  const errors: string[] = [];
  for (const page of [owner, member]) {
    page.on("pageerror", (e) => errors.push(e.message));
    page.on("console", (m) => {
      if (
        m.type() === "error" &&
        /Content Security Policy|Refused to/.test(m.text())
      )
        errors.push("CSP blocked application code");
    });
  }
  try {
    await register(owner, ownerEmail);
    await register(member, memberEmail);
    const tenantA = await create(owner, "Browser organization A");
    const tenantB = await create(member, "Browser organization B");
    await owner.getByRole("link", { name: "Workspace", exact: true }).click();
    await expect(owner).toHaveURL(`/organizations/${tenantA}/workspace`);
    await owner.getByRole("link", { name: /^Contacts/ }).click();
    await expect(
      owner.getByRole("heading", { name: "Contacts", exact: true }),
    ).toBeVisible();
    await owner.getByText("Add contact", { exact: true }).click();
    await owner
      .getByLabel("Name", { exact: true })
      .fill("Browser fixture customer");
    await owner.getByRole("button", { name: "Save contact" }).click();
    await expect(
      owner.getByRole("cell", { name: "Browser fixture customer" }),
    ).toBeVisible();
    await owner.getByRole("link", { name: "Workspace", exact: true }).click();
    await owner.getByRole("link", { name: /^Organization settings/ }).click();
    await owner.getByRole("link", { name: "Documents", exact: true }).click();
    await expect(owner).toHaveURL(`/organizations/${tenantA}/documents`);
    await expect(owner.getByText("No documents on this page.")).toBeVisible();
    if (process.env.RUN_DOCUMENT_PROVIDERS === "1") {
      await owner.getByLabel("UTF-8 plain text, up to 8 KB").setInputFiles({
        name: "browser-fixture.txt",
        mimeType: "text/plain",
        buffer: Buffer.from("Synthetic equipment inspection checklist."),
      });
      await owner.getByRole("button", { name: "Scan and upload" }).click();
      await expect(
        owner.getByText("browser-fixture.txt · ready"),
      ).toBeVisible();
      await owner.getByLabel("Search terms").fill("equipment");
      await owner.getByRole("button", { name: "Search", exact: true }).click();
      await expect(
        owner.getByText("Synthetic equipment inspection checklist."),
      ).toBeVisible();
      const citation = await owner
        .getByRole("link", { name: "Open source citation" })
        .getAttribute("href");
      expect((await a.request.get(citation!)).status()).toBe(200);
      const availabilityUrl = `**/api/v1/organizations/${tenantA}/analytics/analyst`;
      const excerptsUrl = `**/api/v1/organizations/${tenantA}/knowledge/answers`;
      const evidenceResponse = await a.request.get(citation!);
      const source = await evidenceResponse.json();
      await owner.route(availabilityUrl, (route) =>
        route.fulfill({ json: { available: true } }),
      );
      await owner.route(excerptsUrl, (route) => {
        expect(route.request().postDataJSON()).toEqual({ q: "equipment" });
        return route.fulfill({
          json: { excerpts: [{ quote: "inspection checklist.", source }] },
        });
      });
      await owner.reload();
      await owner.getByLabel("Search terms").fill("equipment");
      await owner.getByRole("button", { name: "Search", exact: true }).click();
      await owner
        .getByRole("button", { name: "Find cited excerpts with Gemini" })
        .click();
      await expect(
        owner.getByText("inspection checklist.", { exact: true }),
      ).toBeVisible();
      await owner.unroute(availabilityUrl);
      await owner.unroute(excerptsUrl);
      owner.once("dialog", (dialog) => dialog.accept());
      await owner.getByRole("button", { name: "Remove", exact: true }).click();
      await expect(owner.getByText("No documents on this page.")).toBeVisible();
      expect((await a.request.get(citation!)).status()).toBe(404);
    }
    await owner.getByRole("link", { name: "Organization settings" }).click();
    await owner
      .getByRole("link", { name: "Commercial activity", exact: true })
      .click();
    await expect(owner).toHaveURL(
      `/organizations/${tenantA}/commercial-activity`,
    );
    await expect(
      owner.getByText("No events have been projected for this range."),
    ).toBeVisible();
    await owner.getByLabel("From date (UTC)").fill("2026-11-01");
    await owner.getByLabel("To date (UTC)").fill("2026-11-02");
    await owner.getByRole("button", { name: "Update report" }).click();
    await expect(
      owner.getByRole("heading", { name: "2026-11-01 to 2026-11-02" }),
    ).toBeVisible();
    await expect(owner.getByRole("cell", { name: "2026-11-02" })).toBeVisible();
    await owner.getByRole("link", { name: "Organization settings" }).click();
    const analystPath = `/organizations/${tenantA}/analyst`;
    await owner
      .getByRole("link", { name: "Business Analyst", exact: true })
      .click();
    await expect(owner).toHaveURL(analystPath);
    await expect(
      owner.getByText("The Gemini demo is disabled for this organization."),
    ).toBeVisible();
    const analystApi = `**/api/v1/organizations/${tenantA}/analytics/analyst`;
    await owner.route(analystApi, async (route) => {
      if (route.request().method() === "GET")
        return route.fulfill({ json: { available: true } });
      expect(route.request().postDataJSON()).toEqual({
        from_date: "2026-11-01",
        to_date: "2026-11-01",
        question: "shipments",
      });
      return route.fulfill({
        json: {
          model: "gemini-3.5-flash-lite",
          answer: "The projection includes one shipment.",
          source: {
            from_date: "2026-11-01",
            to_date: "2026-11-01",
            last_projected_at: "2026-11-01T13:00:01Z",
            items: [
              { day: "2026-11-01", orders_shipped: 1, invoices_posted: 0 },
            ],
          },
        },
      });
    });
    await owner.reload();
    await owner.getByLabel("Question").selectOption("shipments");
    await owner.getByLabel("From date (UTC)").fill("2026-11-01");
    await owner.getByLabel("To date (UTC)").fill("2026-11-01");
    await owner.getByRole("button", { name: "Analyze activity" }).click();
    await expect(
      owner.getByText("The projection includes one shipment."),
    ).toBeVisible();
    await expect(owner.getByRole("cell", { name: "2026-11-01" })).toBeVisible();
    await owner.unroute(analystApi);
    // No tenant membership: backend rejects both reads and mutations through the browser proxy.
    expect(
      (
        await b.request.get(`/api/v1/organizations/${tenantA}/settings`)
      ).status(),
    ).toBe(404);
    expect(
      (
        await request(
          b,
          `organizations/${tenantA}/settings`,
          { display_name: "Forbidden" },
          "PATCH",
        )
      ).status(),
    ).toBe(404);
    await owner.goto(`/organizations/${tenantA}/members`);
    await owner.getByLabel("Email address").fill(memberEmail);
    await owner
      .getByRole("button", { name: "Send invitation", exact: true })
      .click();
    await expect(owner.getByRole("status")).toContainText("Invitation queued");
    await member.goto(
      `/invitations/accept#token=${await proof(memberEmail, "Join")}`,
    );
    await expect(member).toHaveURL(/\/invitations\/accept$/);
    await member.getByRole("button", { name: "Accept invitation" }).click();
    await expect(member).toHaveURL(
      new RegExp(`/organizations/${tenantA}/settings$`),
    );
    await expect(
      member.getByRole("link", { name: "Commercial activity" }),
    ).toHaveCount(0);
    await expect(
      member.getByRole("link", { name: "Documents", exact: true }),
    ).toHaveCount(0);
    await expect(
      member.getByRole("link", { name: "Business Analyst" }),
    ).toHaveCount(0);
    expect(
      (
        await b.request.get(`/api/v1/organizations/${tenantA}/memberships`)
      ).status(),
    ).toBe(403);
    expect(
      (
        await request(
          b,
          `organizations/${tenantA}/settings`,
          { display_name: "Forbidden" },
          "PATCH",
        )
      ).status(),
    ).toBe(403);
    const modulesA = `/organizations/${tenantA}/modules`;
    const modulesB = `/organizations/${tenantB}/modules`;
    const notesA = `/organizations/${tenantA}/workspace-notes`;
    const notesB = `/organizations/${tenantB}/workspace-notes`;
    const management = await a.newPage();
    await owner.getByRole("link", { name: "Modules", exact: true }).click();
    await expect(owner).toHaveURL(modulesA);
    await owner.goto(`/organizations/${tenantA}/members`);
    await management.goto(modulesA);
    await previewModule(management, "Install", async () => {
      await management.getByLabel("Version").selectOption("0.1.0");
    });
    await expect(management.getByText("No pinned dependencies.")).toBeVisible();
    // Commit through the real proxy, then drop the response. The UI replays the same key.
    const operationUrl = `**/api/v1/organizations/${tenantA}/module-operations`;
    let committedStatus: number | undefined;
    await management.route(
      operationUrl,
      async (route) => {
        if (route.request().method() !== "POST") return route.continue();
        try {
          committedStatus = (await route.fetch()).status();
        } finally {
          await route.abort();
        }
      },
      { times: 1 },
    );
    await management
      .getByRole("button", { name: "Confirm install", exact: true })
      .click();
    await management
      .getByRole("button", { name: "Retry same command" })
      .click();
    await expect(
      management.getByText("State: Installed", { exact: true }),
    ).toBeVisible();
    expect(committedStatus).toBe(201);
    const installReceipt = management.getByRole("button", {
      name: "View install operation",
    });
    await expect(installReceipt).toHaveCount(1);
    await installReceipt.click();
    await expect(management.getByText(/Status: Succeeded/)).toBeVisible();
    await expect(
      management.getByRole("link", { name: "Workspace Notes" }),
    ).toHaveCount(0);

    const tab = await b.newPage();
    await tab.goto(modulesB);
    await previewModule(tab, "Install");
    await confirmModule(tab, "Install", "Installed");
    await expect(tab.getByText("Browser organization B")).toBeVisible();

    const stalePlan = await a.newPage();
    await stalePlan.goto(modulesA);
    await previewModule(stalePlan, "Activate");
    await previewModule(management, "Configure", async () => {
      await management.getByLabel("Maximum note body length").fill("100");
    });
    await confirmModule(management, "Configure", "Installed");
    await stalePlan
      .getByRole("button", { name: "Confirm activate", exact: true })
      .click();
    await expect(
      stalePlan.getByRole("alert").filter({ hasText: "Preview is stale" }),
    ).toBeVisible();
    await expect(
      stalePlan.getByText("State: Installed", { exact: true }),
    ).toBeVisible();

    await previewModule(management, "Activate");
    await confirmModule(management, "Activate", "Active");
    const writer = await a.newPage();
    await writer.goto(modulesA);
    await writer
      .getByRole("link", { name: "Workspace Notes", exact: true })
      .click();
    await createNote(writer, "Browser note", "<strong>Plain text</strong>");
    await expect(
      writer.getByText("<strong>Plain text</strong>", { exact: true }),
    ).toBeVisible();
    const reader = await b.newPage();
    await reader.goto(modulesA);
    await expect(
      reader.getByRole("button", { name: "Suspend", exact: true }),
    ).toHaveCount(0);
    await reader
      .getByRole("link", { name: "Workspace Notes", exact: true })
      .click();
    await expect(
      reader.getByRole("heading", { name: "Browser note", exact: true }),
    ).toBeVisible();
    await expect(
      reader.getByRole("button", { name: "Create note", exact: true }),
    ).toHaveCount(0);
    await tab.goto(notesB);
    await expect(
      tab
        .getByRole("alert")
        .filter({ hasText: "Workspace Notes is unavailable" }),
    ).toBeVisible();
    await expect(
      tab.getByRole("heading", { name: "Browser note", exact: true }),
    ).toHaveCount(0);
    expect(
      (
        await b.request.get(`/api/v1/organizations/${tenantA}/workspace-notes`)
      ).status(),
    ).toBe(200);
    expect(
      (
        await b.request.get(`/api/v1/organizations/${tenantB}/workspace-notes`)
      ).status(),
    ).toBe(404);
    expect(
      (
        await request(b, `organizations/${tenantA}/workspace-notes`, {
          title: "Denied member",
          body: "",
        })
      ).status(),
    ).toBe(403);
    expect(
      (
        await request(b, `organizations/${tenantA}/module-plans`, {
          action: "suspend",
          module_name: "workspace_notes",
        })
      ).status(),
    ).toBe(403);
    // The member's other organization remains selected in its own tab.
    await expect(tab.getByText("Browser organization B")).toBeVisible();
    await expect(reader.getByText("Browser organization A")).toBeVisible();
    await owner.getByRole("button", { name: "Refresh people" }).click();
    const row = owner.getByRole("row").filter({ hasText: memberEmail });
    await row.getByRole("button", { name: "Make admin", exact: true }).click();
    await expect(owner.getByRole("status")).toContainText("Role updated");
    await member.reload();
    await member
      .getByLabel("Organization name")
      .fill("Browser organization A updated");
    await member.getByRole("button", { name: "Save settings" }).click();
    await expect(member.getByRole("status")).toContainText("Settings saved");
    await reader.getByRole("button", { name: "Refresh notes" }).click();
    await createNote(reader, "Admin note", "");
    await reader.goto(modulesA);
    await expect(
      reader.getByText("State: Active", { exact: true }),
    ).toBeVisible();
    await expect(
      reader.getByRole("button", { name: "Suspend", exact: true }),
    ).toHaveCount(0);
    await expect(
      reader.getByRole("heading", { name: "Operation history" }),
    ).toHaveCount(0);
    expect(
      (
        await request(b, `organizations/${tenantA}/module-plans`, {
          action: "suspend",
          module_name: "workspace_notes",
        })
      ).status(),
    ).toBe(403);
    await reader.goto(notesA);
    await expect(
      reader.getByRole("heading", { name: "Admin note", exact: true }),
    ).toBeVisible();
    await previewModule(management, "Suspend");
    await confirmModule(management, "Suspend", "Suspended");
    await reader.getByRole("button", { name: "Refresh notes" }).click();
    await expect(
      reader
        .getByRole("alert")
        .filter({ hasText: "Workspace Notes is unavailable" }),
    ).toBeVisible();
    await expect(
      reader.getByRole("heading", { name: "Admin note", exact: true }),
    ).toHaveCount(0);
    await expect(
      reader.getByRole("link", { name: "Workspace Notes", exact: true }),
    ).toHaveCount(0);
    await previewModule(management, "Activate");
    await confirmModule(management, "Activate", "Active");
    const originalNotes = (
      await (
        await a.request.get(`/api/v1/organizations/${tenantA}/workspace-notes`)
      ).json()
    ).items;
    await previewModule(management, "Suspend");
    await confirmModule(management, "Suspend", "Suspended");
    await previewModule(management, "Update", async () => {
      await management
        .getByLabel("Confirm your current password")
        .fill(password);
    });
    await confirmModule(management, "Update", "Suspended");
    await previewModule(management, "Activate");
    await confirmModule(management, "Activate", "Active");
    const upgraded = (
      await (
        await a.request.get(`/api/v1/organizations/${tenantA}/workspace-notes`)
      ).json()
    ).items;
    expect(upgraded.map((note: { id: string }) => note.id).sort()).toEqual(
      originalNotes.map((note: { id: string }) => note.id).sort(),
    );
    expect(
      upgraded.every(
        (note: { category: string }) => note.category === "general",
      ),
    ).toBe(true);
    await previewModule(management, "Suspend");
    await confirmModule(management, "Suspend", "Suspended");
    await previewModule(management, "Uninstall", async () => {
      await management
        .getByRole("checkbox", {
          name: "I understand that data will be retained.",
        })
        .check();
      await management
        .getByLabel("Confirm your current password")
        .fill(password);
    });
    await confirmModule(management, "Uninstall", "Uninstalled");
    expect(
      (
        await b.request.get(`/api/v1/organizations/${tenantA}/workspace-notes`)
      ).status(),
    ).toBe(404);
    await previewModule(management, "Reinstall");
    await confirmModule(management, "Reinstall", "Installed");
    expect(
      (
        await a.request.get(`/api/v1/organizations/${tenantA}/workspace-notes`)
      ).status(),
    ).toBe(404);
    await previewModule(management, "Activate");
    await confirmModule(management, "Activate", "Active");
    const reinstalled = (
      await (
        await a.request.get(`/api/v1/organizations/${tenantA}/workspace-notes`)
      ).json()
    ).items;
    expect(reinstalled.map((note: { id: string }) => note.id).sort()).toEqual(
      originalNotes.map((note: { id: string }) => note.id).sort(),
    );
    await reader.getByRole("button", { name: "Refresh notes" }).click();
    await expect(
      reader.getByRole("heading", { name: "Browser note", exact: true }),
    ).toBeVisible();
    owner.once("dialog", (dialog) => dialog.accept());
    await row.getByRole("button", { name: "Remove", exact: true }).click();
    await expect(owner.getByRole("status")).toContainText("Membership removed");
    expect(
      (
        await b.request.get(`/api/v1/organizations/${tenantA}/settings`)
      ).status(),
    ).toBe(404);
    expect(
      (
        await b.request.get(`/api/v1/organizations/${tenantA}/workspace-notes`)
      ).status(),
    ).toBe(404);
    await reader.getByRole("button", { name: "Refresh notes" }).click();
    await expect(
      reader.getByRole("alert").filter({ hasText: "Resource not found" }),
    ).toBeVisible();
    await expect(
      reader.getByRole("heading", { name: "Browser note", exact: true }),
    ).toHaveCount(0);
    await owner.goto(`/organizations/${tenantA}/audit`);
    await expect(
      owner.getByRole("cell", {
        name: "platform.membership.removed",
        exact: true,
      }),
    ).toBeVisible();
    // An already authenticated second browser is revoked by password reset.
    const old = await browser.newContext();
    const oldPage = await old.newPage();
    await login(oldPage, ownerEmail, password);
    await owner.goto("/forgot-password");
    await owner.getByLabel("Email address").fill(ownerEmail);
    await owner.getByRole("button", { name: "Send email" }).click();
    await expect(owner.getByRole("status")).toContainText("queued");
    await owner.goto(
      `/reset-password#token=${await proof(ownerEmail, "Reset")}`,
    );
    await expect(owner).toHaveURL(/\/reset-password$/);
    await owner.getByLabel("Password ·").fill("A replacement browser password");
    await owner.getByRole("button", { name: "Save new password" }).click();
    await expect(owner.getByRole("status")).toContainText("Completed");
    expect((await old.request.get("/api/v1/auth/session")).status()).toBe(401);
    await old.close();
    await login(owner, ownerEmail, "A replacement browser password");
    await owner.setViewportSize({ width: 390, height: 844 });
    await expect(owner.getByRole("heading", { level: 1 })).toHaveText(
      "Your organizations.",
    );
    expect(
      await owner.evaluate(
        () => document.documentElement.scrollWidth <= window.innerWidth,
      ),
    ).toBe(true);
    expect(errors).toEqual([]);
  } finally {
    await a.close();
    await b.close();
  }
});
