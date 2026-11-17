import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import type { Session } from "./platform";
export async function requireSession(verified = true): Promise<Session> {
  const jar = await cookies();
  const cookie =
    jar.get("__Host-busiimu_session") || jar.get("busiimu_session");
  if (!cookie) redirect("/login");
  const origin = process.env.PLATFORM_API_ORIGIN || "http://127.0.0.1:8000";
  const response = await fetch(new URL("/api/v1/auth/session", origin), {
    headers: { Cookie: `${cookie.name}=${cookie.value}` },
    cache: "no-store",
    signal: AbortSignal.timeout(10000),
  });
  if (response.status === 401) redirect("/login");
  if (!response.ok) throw new Error("Account service temporarily unavailable");
  const session: Session = await response.json();
  if (verified && session.status !== "active") redirect("/verify-email");
  return session;
}
