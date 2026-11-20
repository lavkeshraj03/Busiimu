"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import type { OrganizationSettings, Session } from "@/lib/platform";
import { Notice, Shell } from "./shell";

export function ModuleShell({
  id,
  session,
  organization,
  notes,
  view,
  children,
}: {
  id: string;
  session: Session;
  organization?: OrganizationSettings;
  notes: boolean;
  view: "modules" | "workspace-notes";
  children: React.ReactNode;
}) {
  return (
    <Shell email={session.email}>
      <section className="page-heading">
        <Link className="back" href="/organizations">
          ← All organizations
        </Link>
        <h1>{view === "modules" ? "Modules" : "Workspace Notes"}</h1>
        {organization && (
          <p>
            {organization.display_name} ·{" "}
            <span className="badge">{organization.role}</span>
          </p>
        )}
      </section>
      {organization && (
        <nav className="tabs" aria-label="Organization">
          <Link href={`/organizations/${id}/settings`}>Settings</Link>
          <Link
            href={`/organizations/${id}/modules`}
            aria-current={view === "modules" ? "page" : undefined}
          >
            Modules
          </Link>
          {notes && (
            <Link
              href={`/organizations/${id}/workspace-notes`}
              aria-current={view === "workspace-notes" ? "page" : undefined}
            >
              Workspace Notes
            </Link>
          )}
        </nav>
      )}
      {children}
    </Shell>
  );
}

// Discard responses from older loads, including when a tab changes organizations.
export function useModuleView<T>(load: (signal: AbortSignal) => Promise<T>) {
  const [data, setData] = useState<T>();
  const [error, setError] = useState<unknown>();
  const [loading, setLoading] = useState(true);
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    const refresh = () => setRevision((value) => value + 1);
    window.addEventListener("focus", refresh);
    window.addEventListener("pageshow", refresh);
    return () => {
      window.removeEventListener("focus", refresh);
      window.removeEventListener("pageshow", refresh);
    };
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    void Promise.resolve().then(async () => {
      if (controller.signal.aborted) return;
      setLoading(true);
      try {
        const latest = await load(controller.signal);
        if (!controller.signal.aborted) {
          setData(latest);
          setError(undefined);
        }
      } catch (failure) {
        if (!controller.signal.aborted) {
          setData(undefined);
          setError(failure);
        }
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    });
    return () => controller.abort();
  }, [load, revision]);
  return {
    data,
    error,
    loading,
    refresh: () => setRevision((value) => value + 1),
  };
}

export function ModuleFeedback({
  error,
  message,
}: {
  error: string;
  message: string;
}) {
  return (
    <>
      <Notice message={error} error />
      <Notice message={message} />
    </>
  );
}
