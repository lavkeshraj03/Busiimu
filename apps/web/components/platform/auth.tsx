"use client";
import { navigateFresh } from "@/lib/platform";
import Link from "next/link";
import { useEffect, useState } from "react";
import { ApiError, mutate } from "@/lib/platform";
import { Notice, Shell } from "./shell";
export type AuthMode =
  | "login"
  | "register"
  | "verify-email"
  | "forgot-password"
  | "reset-password"
  | "invitation";
const headings: Record<AuthMode, string> = {
  login: "Welcome back.",
  register: "Start with your account.",
  "verify-email": "Verify your email.",
  "forgot-password": "Reset your password.",
  "reset-password": "Choose a new password.",
  invitation: "Join your organization.",
};
export function AuthForm({ mode }: { mode: AuthMode }) {
  const [proof, setProof] = useState("");
  const [message, setMessage] = useState("");
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    const params = new URLSearchParams(window.location.hash.slice(1));
    const token = params.get("token");
    if (token) {
      queueMicrotask(() => setProof(token));
      window.history.replaceState(null, "", window.location.pathname);
    }
  }, []);
  const needsEmail =
    ["login", "register", "forgot-password"].includes(mode) ||
    (mode === "verify-email" && !proof);
  const needsPassword = ["login", "register", "reset-password"].includes(mode);
  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setFailed(false);
    setMessage("");
    const form = new FormData(event.currentTarget);
    try {
      if (mode === "login") {
        const data = await mutate<{ status: string }>("auth/login", {
          email: form.get("email"),
          password: form.get("password"),
        });
        navigateFresh(
          data.status === "active" ? "/organizations" : "/verify-email",
        );
      } else if (mode === "register") {
        await mutate("auth/register", {
          email: form.get("email"),
          password: form.get("password"),
        });
        setMessage(
          "If eligible, a verification email has been queued. Open its link to verify, then sign in.",
        );
      } else if (
        mode === "forgot-password" ||
        (mode === "verify-email" && !proof)
      ) {
        await mutate(
          mode === "forgot-password"
            ? "auth/password-reset-requests"
            : "auth/email-verification-requests",
          { email: form.get("email") },
        );
        setMessage(
          "If eligible, an email has been queued. Check your inbox when email delivery is enabled.",
        );
      } else if (mode === "invitation") {
        const data = await mutate<{ organization_id: string }>(
          "invitation-acceptances",
          { token: proof },
        );
        navigateFresh(`/organizations/${data.organization_id}/settings`);
      } else {
        await mutate(
          mode === "reset-password"
            ? "auth/password-resets"
            : "auth/email-verifications",
          {
            token: proof,
            ...(mode === "reset-password"
              ? { password: form.get("password") }
              : {}),
          },
        );
        setProof("");
        setMessage("Completed. Sign in to continue.");
      }
    } catch (error) {
      setFailed(true);
      setMessage(
        error instanceof ApiError &&
          error.status === 401 &&
          mode === "invitation"
          ? "Sign in with the invited email, then reopen your invitation link."
          : error instanceof Error
            ? error.message
            : "Request failed. Try again.",
      );
    } finally {
      setBusy(false);
    }
  }
  return (
    <Shell>
      <section className="auth-grid">
        <div>
          <p className="eyebrow">YOUR BUSINESS STARTS HERE</p>
          <h1>{headings[mode]}</h1>
          <p className="description">
            One account. A clear place for your organizations and the people who
            make them work.
          </p>
        </div>
        <div className="card">
          <h2>{mode === "login" ? "Sign in to Busiimu" : headings[mode]}</h2>
          <Notice message={message} error={failed} />
          <form onSubmit={submit}>
            {needsEmail && (
              <label>
                Email address
                <input
                  type="email"
                  name="email"
                  autoComplete="email"
                  required
                  maxLength={320}
                />
              </label>
            )}
            {needsPassword && (
              <label>
                {mode === "login" ? "Password" : "Password · 15–128 characters"}
                <input
                  type="password"
                  name="password"
                  autoComplete={
                    mode === "login" ? "current-password" : "new-password"
                  }
                  minLength={mode === "login" ? 1 : 15}
                  maxLength={128}
                  required
                />
              </label>
            )}
            {mode === "invitation" && (
              <p>
                Accept this invitation using the verified account matching the
                invited email. Already signed out? Sign in, then reopen the
                email link.
              </p>
            )}
            {mode === "reset-password" && !proof && (
              <p>Open the reset link from your email to continue.</p>
            )}
            <button
              disabled={
                busy ||
                (["reset-password", "invitation"].includes(mode) && !proof)
              }
            >
              {busy
                ? "Please wait…"
                : mode === "login"
                  ? "Sign in →"
                  : mode === "register"
                    ? "Create account →"
                    : mode === "invitation"
                      ? "Accept invitation →"
                      : mode === "verify-email" && proof
                        ? "Verify email →"
                        : mode === "reset-password"
                          ? "Save new password →"
                          : "Send email →"}
            </button>
          </form>
          <div className="links">
            <Link href="/login">Sign in</Link>
            <Link href="/register">Create an account</Link>
            <Link href="/forgot-password">Forgot password?</Link>
          </div>
        </div>
      </section>
    </Shell>
  );
}
