"use client";
import { navigateFresh } from "@/lib/platform";
import Link from "next/link";
import { useState } from "react";
import { mutate } from "@/lib/platform";
export function Shell({
  children,
  email,
}: {
  children: React.ReactNode;
  email?: string;
}) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function logout() {
    setBusy(true);
    try {
      await mutate("auth/logout");
      navigateFresh("/login");
    } catch {
      setError("Sign out failed. Please try again.");
      setBusy(false);
    }
  }
  return (
    <main className="platform">
      <header>
        <Link className="brand" href="/" aria-label="Busiimu home">
          <span className="mark" aria-hidden="true">
            B
          </span>
          Busiimu
        </Link>
        <nav aria-label="Account">
          <Link href="/organizations">Organizations</Link>
          {email ? (
            <>
              <Link href="/account">Account</Link>
              <button className="quiet" onClick={logout} disabled={busy}>
                Sign out
              </button>
            </>
          ) : (
            <Link href="/login">Sign in</Link>
          )}
        </nav>
      </header>
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
      {children}
      <footer>
        <span>BUSIIMU</span>
        <span>{email || "Your business, together."}</span>
      </footer>
    </main>
  );
}
export function Notice({
  message,
  error = false,
}: {
  message: string;
  error?: boolean;
}) {
  return message ? (
    <p className={error ? "error" : "notice"} role={error ? "alert" : "status"}>
      {message}
    </p>
  ) : null;
}
