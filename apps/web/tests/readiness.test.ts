import { afterEach, describe, expect, it, vi } from "vitest";
import { checkReadiness } from "../lib/readiness";

afterEach(() => vi.unstubAllGlobals());
describe("readiness", () => {
  it("reports ready only for a successful, valid API response", async () => {
    const fetch = vi
      .fn()
      .mockResolvedValue(new Response(JSON.stringify({ status: "ok" })));
    vi.stubGlobal("fetch", fetch);
    expect(await checkReadiness("http://localhost:8000/")).toBe("ready");
    expect(fetch.mock.calls[0][0]).toBe("http://localhost:8000/health/ready");
    expect(fetch.mock.calls[0][1].cache).toBe("no-store");
  });
  it.each([503, 500, 404])(
    "reports unavailable for HTTP %i",
    async (status) => {
      vi.stubGlobal(
        "fetch",
        vi.fn().mockResolvedValue(new Response("{}", { status })),
      );
      expect(await checkReadiness("http://localhost:8000")).toBe("unavailable");
    },
  );
  it.each([{}, { status: "starting" }, null])(
    "rejects misleading payload %j",
    async (body) => {
      vi.stubGlobal(
        "fetch",
        vi.fn().mockResolvedValue(new Response(JSON.stringify(body))),
      );
      expect(await checkReadiness("http://localhost:8000")).toBe("unavailable");
    },
  );
  it("handles network failure without exposing internals", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockRejectedValue(new Error("private connection detail")),
    );
    expect(await checkReadiness("http://localhost:8000")).toBe("unavailable");
  });
  it("handles invalid JSON", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("not json")));
    expect(await checkReadiness("http://localhost:8000")).toBe("unavailable");
  });
});
