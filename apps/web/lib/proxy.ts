// A fixed destination and explicit header lists prevent an open proxy or cookie leaks.
const inputHeaders = [
  "cookie",
  "origin",
  "x-csrf-token",
  "idempotency-key",
  "if-match",
  "x-request-id",
  "content-type",
  "accept",
];
export async function forward(
  request: Request,
  segments: string[],
  origin: string,
): Promise<Response> {
  const requestId = crypto.randomUUID();
  const fail = (status: number, message: string) =>
    Response.json(
      {
        error: { code: "request_failed", message, details: [] },
        request_id: requestId,
      },
      {
        status,
        headers: { "Cache-Control": "no-store", "X-Request-ID": requestId },
      },
    );
  let upstream: URL;
  try {
    upstream = new URL(origin);
  } catch {
    return fail(503, "Service configuration unavailable");
  }
  if (
    !["http:", "https:"].includes(upstream.protocol) ||
    upstream.username ||
    upstream.password ||
    upstream.pathname !== "/" ||
    upstream.search ||
    upstream.hash
  )
    return fail(503, "Service configuration unavailable");
  if (
    !segments.length ||
    ![
      "auth",
      "organizations",
      "invitation-acceptances",
      "module-catalogue",
    ].includes(segments[0]) ||
    segments.some((s) => !/^[A-Za-z0-9_-]+$/.test(s))
  )
    return fail(404, "Resource not found");
  const target = new URL(
    `/api/v1/${segments.map(encodeURIComponent).join("/")}`,
    upstream,
  );
  target.search = new URL(request.url).search;
  const headers = new Headers();
  for (const name of inputHeaders) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 15000);
  try {
    let body: Uint8Array | undefined;
    if (!["GET", "HEAD"].includes(request.method)) {
      const reader = request.body?.getReader();
      const chunks: Uint8Array[] = [];
      let size = 0;
      if (reader) {
        const aborted = new Promise<never>((_, reject) =>
          controller.signal.addEventListener(
            "abort",
            () => reject(new Error("Timed out")),
            { once: true },
          ),
        );
        while (true) {
          const { value, done } = await Promise.race([reader.read(), aborted]);
          if (done) break;
          size += value.byteLength;
          if (size > 16384) {
            await reader.cancel();
            return fail(413, "Request is too large");
          }
          chunks.push(value);
        }
      }
      body = new Uint8Array(size);
      let offset = 0;
      for (const part of chunks) {
        body.set(part, offset);
        offset += part.byteLength;
      }
    }
    const response = await fetch(target, {
      method: request.method,
      headers,
      body: body as BodyInit | undefined,
      cache: "no-store",
      redirect: "manual",
      signal: controller.signal,
    });
    const outgoing = new Headers({
      "Cache-Control": "no-store",
      "X-Content-Type-Options": "nosniff",
    });
    for (const name of [
      "content-type",
      "x-request-id",
      "etag",
      "retry-after",
      "allow",
    ]) {
      const value = response.headers.get(name);
      if (value) outgoing.set(name, value);
    }
    for (const cookie of response.headers.getSetCookie())
      outgoing.append("Set-Cookie", cookie);
    // The API has no redirect contract. Never forward a redirect to another destination.
    if (response.status >= 300 && response.status < 400)
      return fail(502, "Unexpected service response");
    const data =
      response.status === 204 || request.method === "HEAD"
        ? null
        : await response.arrayBuffer();
    return new Response(data, {
      status: response.status,
      headers: outgoing,
    });
  } catch {
    return fail(503, "Service temporarily unavailable");
  } finally {
    clearTimeout(timeout);
  }
}
