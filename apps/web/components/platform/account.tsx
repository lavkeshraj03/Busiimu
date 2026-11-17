"use client";
import { navigateFresh } from "@/lib/platform";
import { useState } from "react";
import { mutate, type Session } from "@/lib/platform";
import { Notice, Shell } from "./shell";
export function Account({ session }: { session: Session }) {
  const [message, setMessage] = useState("");
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState(false);
  async function submit(
    event: React.FormEvent<HTMLFormElement>,
    revoke = false,
  ) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    setBusy(true);
    setFailed(false);
    setMessage("");
    try {
      if (revoke) {
        await mutate("auth/reauthentication", {
          password: data.get("password"),
        });
        await mutate("auth/session-revocations");
        navigateFresh("/login");
      } else {
        await mutate(
          "auth/password",
          {
            password: data.get("password"),
            new_password: data.get("new_password"),
          },
          "PUT",
        );
        form.reset();
        setMessage("Password updated. Other sessions have been revoked.");
      }
    } catch (e) {
      setFailed(true);
      setMessage(e instanceof Error ? e.message : "Request failed");
    } finally {
      setBusy(false);
    }
  }
  return (
    <Shell email={session.email}>
      <section className="page-heading">
        <p className="eyebrow">ACCOUNT SECURITY</p>
        <h1>Your account.</h1>
        <p>{session.email}</p>
      </section>
      <Notice message={message} error={failed} />
      <div className="settings-grid">
        <form className="card" onSubmit={submit}>
          <h2>Change password</h2>
          <label>
            Current password
            <input
              name="password"
              type="password"
              autoComplete="current-password"
              maxLength={128}
              required
            />
          </label>
          <label>
            New password · 15–128 characters
            <input
              name="new_password"
              type="password"
              autoComplete="new-password"
              minLength={15}
              maxLength={128}
              required
            />
          </label>
          <button disabled={busy}>Update password</button>
        </form>
        <form className="card" onSubmit={(e) => void submit(e, true)}>
          <h2>Sign out everywhere</h2>
          <p>Revoke all sessions, including this browser.</p>
          <label>
            Current password
            <input
              name="password"
              type="password"
              autoComplete="current-password"
              maxLength={128}
              required
            />
          </label>
          <button className="danger" disabled={busy}>
            Revoke all sessions
          </button>
        </form>
      </div>
    </Shell>
  );
}
