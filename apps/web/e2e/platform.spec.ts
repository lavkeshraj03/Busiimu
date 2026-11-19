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
async function moduleCommand(
  context: BrowserContext,
  tenant: string,
  action: string,
  configuration?: object,
  targetVersion?: string,
) {
  const command = {
    action,
    module_name: "workspace_notes",
    ...(configuration ? { configuration } : {}),
    ...(action === "install"
      ? { target_version: targetVersion || "0.1.0" }
      : {}),
    ...(action === "update" ? { target_version: targetVersion } : {}),
    ...(action === "uninstall" ? { confirm_retained_data: true } : {}),
  };
  const preview = await request(
    context,
    `organizations/${tenant}/module-plans`,
    command,
  );
  expect(preview.status()).toBe(200);
  const { plan_hash, release_fingerprint, expected_revision } =
    await preview.json();
  const applied = await request(
    context,
    `organizations/${tenant}/module-operations`,
    {
      ...command,
      plan_hash,
      release_fingerprint,
      expected_revision,
    },
  );
  expect(applied.status()).toBe(action === "install" ? 201 : 200);
}
test("verified accounts, two organizations, invitations, stale membership, audit and password reset", async ({
  browser,
}) => {
  const a = await browser.newContext();
  const b = await browser.newContext();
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
    // Exercise the installed backend through the actual authenticated web proxy.
    expect((await a.request.get("/api/v1/module-catalogue")).status()).toBe(
      200,
    );
    await moduleCommand(a, tenantA, "install");
    await moduleCommand(b, tenantB, "install");
    expect(
      (
        await a.request.get(`/api/v1/organizations/${tenantA}/workspace-notes`)
      ).status(),
    ).toBe(404);
    await moduleCommand(a, tenantA, "activate");
    expect(
      (
        await request(a, `organizations/${tenantA}/workspace-notes`, {
          title: "Browser note",
          body: "Plain text",
        })
      ).status(),
    ).toBe(201);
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
    // Separate tabs retain their explicit organization selectors.
    const tab = await b.newPage();
    await tab.goto(`/organizations/${tenantB}/settings`);
    await expect(tab.getByRole("heading", { level: 1 })).toHaveText(
      "Browser organization B",
    );
    await expect(member.getByRole("heading", { level: 1 })).toHaveText(
      "Browser organization A",
    );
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
    expect(
      (
        await request(b, `organizations/${tenantA}/workspace-notes`, {
          title: "Admin note",
          body: "",
        })
      ).status(),
    ).toBe(201);
    await moduleCommand(a, tenantA, "suspend");
    expect(
      (
        await b.request.get(`/api/v1/organizations/${tenantA}/workspace-notes`)
      ).status(),
    ).toBe(404);
    await moduleCommand(a, tenantA, "configure", { maximum_body_length: 100 });
    await moduleCommand(a, tenantA, "activate");
    expect(
      (
        await (
          await b.request.get(
            `/api/v1/organizations/${tenantA}/workspace-notes`,
          )
        ).json()
      ).total,
    ).toBe(2);
    const originalNotes = (
      await (
        await a.request.get(`/api/v1/organizations/${tenantA}/workspace-notes`)
      ).json()
    ).items;
    await moduleCommand(a, tenantA, "suspend");
    await moduleCommand(a, tenantA, "update", undefined, "0.2.0");
    await moduleCommand(a, tenantA, "activate");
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
    await moduleCommand(a, tenantA, "suspend");
    await moduleCommand(a, tenantA, "uninstall");
    expect(
      (
        await b.request.get(`/api/v1/organizations/${tenantA}/workspace-notes`)
      ).status(),
    ).toBe(404);
    await moduleCommand(a, tenantA, "install", undefined, "0.2.0");
    expect(
      (
        await a.request.get(`/api/v1/organizations/${tenantA}/workspace-notes`)
      ).status(),
    ).toBe(404);
    await moduleCommand(a, tenantA, "activate");
    const reinstalled = (
      await (
        await a.request.get(`/api/v1/organizations/${tenantA}/workspace-notes`)
      ).json()
    ).items;
    expect(reinstalled.map((note: { id: string }) => note.id).sort()).toEqual(
      originalNotes.map((note: { id: string }) => note.id).sort(),
    );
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
    await member.reload();
    await expect(
      member.getByRole("alert").filter({ hasText: "Resource not found" }),
    ).toContainText("Resource not found");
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
