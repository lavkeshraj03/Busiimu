export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
    public operationId?: string,
  ) {
    super(message);
  }
}
export async function api<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const response = await fetch(`/api/v1/${path}`, {
    ...options,
    cache: "no-store",
    credentials: "same-origin",
  });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new ApiError(
      body?.error?.message || "Service unavailable. Try again.",
      response.status,
      typeof body?.operation_id === "string" ? body.operation_id : undefined,
    );
  }
  return response.status === 204 ? (undefined as T) : response.json();
}
export async function mutate<T>(
  path: string,
  body?: unknown,
  method = "POST",
  headers: Record<string, string> = {},
): Promise<T> {
  const csrf = await api<{ csrf_token: string }>("auth/csrf");
  return api<T>(path, {
    method,
    headers: {
      "Content-Type": "application/json",
      "X-CSRF-Token": csrf.csrf_token,
      ...headers,
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
}
export type Session = {
  user_id: string;
  email: string;
  status: string;
  expires_at: string;
  email_delivery_configured: boolean;
};
export type Organization = {
  id: string;
  display_name: string;
  role: string;
  membership_id: string;
};
export type OrganizationSettings = {
  id: string;
  display_name: string;
  timezone: string;
  locale: string;
  version: number;
  role: string;
  permissions: string[];
};
export type Page<T> = {
  items: T[];
  limit: number;
  offset: number;
  total: number;
};

// Authentication changes require a new server document and fresh cookie validation.
export function navigateFresh(path: string) {
  const target = new URL(path, window.location.origin);
  if (target.origin !== window.location.origin)
    throw new Error("Invalid navigation");
  window.location.assign(target.href);
}
