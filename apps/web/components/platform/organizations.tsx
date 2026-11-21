"use client";
import { navigateFresh } from "@/lib/platform";
import Link from "next/link";
import { useEffect, useState, useRef } from "react";
import {
  api,
  mutate,
  type Organization,
  type Page,
  type Session,
} from "@/lib/platform";
import { Notice, Shell } from "./shell";
export function Organizations({
  session,
  create = false,
}: {
  session: Session;
  create?: boolean;
}) {
  const [items, setItems] = useState<Organization[] | null>(null);
  const [page, setPage] = useState(0);
  const [total, setTotal] = useState(0);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const key = useRef("");
  useEffect(() => {
    let active = true;
    if (!create)
      api<Page<Organization>>(`organizations?offset=${page * 25}`)
        .then((p) => {
          if (active) {
            setItems(p.items);
            setTotal(p.total);
          }
        })
        .catch((e) => {
          if (active) setError(e.message);
        });
    return () => {
      active = false;
    };
  }, [create, page]);
  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    key.current ||= crypto.randomUUID();
    const form = new FormData(event.currentTarget);
    try {
      const result = await mutate<{ id: string }>(
        "organizations",
        { display_name: form.get("display_name") },
        "POST",
        { "Idempotency-Key": key.current },
      );
      navigateFresh(`/organizations/${result.id}/settings`);
    } catch (e) {
      setError(
        e instanceof Error ? e.message : "Could not create organization",
      );
      setBusy(false);
    }
  }
  return (
    <Shell email={session.email}>
      <section className="page-heading">
        <p className="eyebrow">WORKSPACE</p>
        <h1>{create ? "Make it yours." : "Your organizations."}</h1>
        <p className="description">
          {create
            ? "Give your organization a name. You’ll become its first owner."
            : "Choose where you want to work. Membership and permissions apply to each organization."}
        </p>
      </section>
      <Notice message={error} error />
      {!session.email_delivery_configured && (
        <p className="notice">
          Email delivery is disabled. Queued messages will not be sent until
          delivery is enabled.
        </p>
      )}
      {create ? (
        <form className="card narrow" onSubmit={submit}>
          <label>
            Organization name
            <input
              name="display_name"
              onChange={() => {
                key.current = "";
              }}
              required
              maxLength={120}
            />
          </label>
          <button disabled={busy}>
            {busy ? "Creating…" : "Create organization →"}
          </button>
        </form>
      ) : (
        <>
          <div className="toolbar">
            <h2>Organizations</h2>
            <Link className="button" href="/organizations/new">
              Create organization +
            </Link>
          </div>
          <div className="org-grid">
            {items === null && !error ? (
              <p role="status">Loading organizations…</p>
            ) : items?.length ? (
              items.map((o) => (
                <Link
                  className="org-card"
                  key={o.id}
                  href={`/organizations/${o.id}/workspace`}
                >
                  <span className="org-icon">
                    {o.display_name.slice(0, 1).toUpperCase()}
                  </span>
                  <h2>{o.display_name}</h2>
                  <span className="badge">{o.role}</span>
                  <span className="open">Open organization ↗</span>
                </Link>
              ))
            ) : (
              !error && (
                <div className="card">
                  <h2>A place for your team.</h2>
                  <p>
                    Create your first organization, or open an invitation from
                    your email.
                  </p>
                </div>
              )
            )}
          </div>
          {total > 25 && (
            <div className="pager">
              <button
                className="quiet"
                disabled={page === 0}
                onClick={() => setPage(page - 1)}
              >
                Previous
              </button>
              <span>
                {page * 25 + 1}–{Math.min((page + 1) * 25, total)} of {total}
              </span>
              <button
                className="quiet"
                disabled={(page + 1) * 25 >= total}
                onClick={() => setPage(page + 1)}
              >
                Next
              </button>
            </div>
          )}
        </>
      )}
    </Shell>
  );
}
