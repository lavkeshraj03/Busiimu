import { afterEach, describe, expect, it, vi } from "vitest";
import { forward } from "../lib/proxy";
afterEach(() => vi.unstubAllGlobals());
describe("same-origin API boundary", () => {
  it("forwards the verified module catalogue through the fixed API destination", async () => {
    const fetcher = vi.fn(async () => Response.json({ packages: [] }));
    vi.stubGlobal("fetch", fetcher);
    const response = await forward(
      new Request("http://localhost:3000/api/v1/module-catalogue"),
      ["module-catalogue"],
      "http://platform-api:8000",
    );
    expect(response.status).toBe(200);
    const [url] = fetcher.mock.calls[0] as unknown as [URL];
    expect(String(url)).toBe(
      "http://platform-api:8000/api/v1/module-catalogue",
    );
  });
  it("forwards fixed destination, cookies, CSRF and multiple Set-Cookie headers", async () => {
    const fetcher = vi.fn(async () => {
      const headers = new Headers({
        "Content-Type": "application/json",
        ETag: '"2"',
      });
      headers.append("Set-Cookie", "busiimu_session=opaque; HttpOnly; Path=/");
      headers.append("Set-Cookie", "busiimu_preauth=; Max-Age=0; Path=/");
      return new Response('{"status":"active"}', { headers });
    });
    vi.stubGlobal("fetch", fetcher);
    const request = new Request("http://localhost:3000/api/v1/auth/login", {
      method: "POST",
      headers: {
        Cookie: "busiimu_preauth=pre",
        Origin: "http://localhost:3000",
        "X-CSRF-Token": "csrf",
        "X-Forwarded-Host": "attacker.example",
        Authorization: "Bearer untrusted",
        "Content-Type": "application/json",
      },
      body: '{"email":"synthetic@example.com"}',
    });
    const response = await forward(
      request,
      ["auth", "login"],
      "http://platform-api:8000",
    );
    expect(response.status).toBe(200);
    expect(response.headers.getSetCookie()).toHaveLength(2);
    expect(response.headers.get("cache-control")).toBe("no-store");
    const [url, options] = fetcher.mock.calls[0] as unknown as [
      URL,
      RequestInit,
    ];
    expect(url.href).toBe("http://platform-api:8000/api/v1/auth/login");
    const headers = new Headers(options.headers);
    expect(headers.get("cookie")).toBe("busiimu_preauth=pre");
    expect(headers.get("x-csrf-token")).toBe("csrf");
    expect(headers.has("authorization")).toBe(false);
    expect(headers.has("x-forwarded-host")).toBe(false);
    expect(options.redirect).toBe("manual");
  });
  it.each([
    ["auth", ".."],
    ["https:", "attacker"],
    ["auth", "%2F"],
    ["openapi.json"],
  ])("rejects unsupported or ambiguous paths %j", async (...segments) => {
    const fetcher = vi.fn();
    vi.stubGlobal("fetch", fetcher);
    expect(
      (
        await forward(
          new Request("http://localhost/api/v1"),
          segments as string[],
          "http://api:8000",
        )
      ).status,
    ).toBe(404);
    expect(fetcher).not.toHaveBeenCalled();
  });
  it("bounds actual bytes regardless of a supplied Content-Length", async () => {
    const fetcher = vi.fn();
    vi.stubGlobal("fetch", fetcher);
    const response = await forward(
      new Request("http://localhost/api/v1/auth/login", {
        method: "POST",
        headers: { "Content-Length": "1" },
        body: "a".repeat(16385),
      }),
      ["auth", "login"],
      "http://api:8000",
    );
    expect(response.status).toBe(413);
    expect(fetcher).not.toHaveBeenCalled();
  });
  it("refuses upstream redirects and invalid destinations", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(
        async () =>
          new Response(null, {
            status: 302,
            headers: { Location: "https://attacker.example" },
          }),
      ),
    );
    expect(
      (
        await forward(
          new Request("http://localhost/"),
          ["auth", "csrf"],
          "http://api:8000",
        )
      ).status,
    ).toBe(502);
    expect(
      (
        await forward(
          new Request("http://localhost/"),
          ["auth", "csrf"],
          "invalid",
        )
      ).status,
    ).toBe(503);
  });
});
