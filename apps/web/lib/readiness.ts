export type ConnectionState = "checking" | "ready" | "unavailable";
export async function checkReadiness(
  baseUrl: string,
  signal?: AbortSignal,
): Promise<ConnectionState> {
  try {
    const response = await fetch(`${baseUrl.replace(/\/$/, "")}/health/ready`, {
      cache: "no-store",
      signal: signal
        ? AbortSignal.any([signal, AbortSignal.timeout(5000)])
        : AbortSignal.timeout(5000),
    });
    if (!response.ok) return "unavailable";
    const body: unknown = await response.json();
    return typeof body === "object" &&
      body !== null &&
      "status" in body &&
      body.status === "ok"
      ? "ready"
      : "unavailable";
  } catch {
    return "unavailable";
  }
}
