"use client";

import Link from "next/link";
import { useEffect, useRef, useState, type FormEvent } from "react";
import {
  businessAreas,
  type BusinessArea,
  type Collection,
} from "@/lib/business-areas";
import {
  api,
  mutate,
  type OrganizationSettings,
  type Page,
} from "@/lib/platform";
import { Notice, Shell } from "./shell";

const shortcuts = [
  {
    path: "commercial-activity",
    name: "Commercial activity",
    icon: "▥",
    summary: "Daily shipments and invoice activity.",
    permission: "events.read",
  },
  {
    path: "documents",
    name: "Documents",
    icon: "▤",
    summary: "Search passages and open source citations.",
    permission: "knowledge.read",
  },
  {
    path: "analyst",
    name: "Business Analyst",
    icon: "✦",
    summary: "Explore the synthetic Gemini demo.",
    permission: "events.read",
  },
  {
    path: "modules",
    name: "Modules",
    icon: "◇",
    summary: "Browse the catalog and manage installed tools.",
    permission: "platform.module.read",
  },
  {
    path: "settings",
    name: "Organization settings",
    icon: "⚙",
    summary: "Preferences, people, and access.",
    permission: "platform.organization.read",
  },
];

type RecordRow = { id: string } & Record<string, unknown>;

function errorText(error: unknown) {
  return error instanceof Error ? error.message : "Unable to load this view.";
}

function cell(value: unknown, format: Collection["fields"][number][2]) {
  if (value === null || value === undefined || value === "") return "—";
  if (format === "yes-no") return value === true ? "Yes" : "No";
  if (typeof value !== "string" && typeof value !== "number") return "—";
  const text = String(value);
  if (format === "date") return text.slice(0, 10);
  if (format === "reference")
    return <code title={text}>{text.slice(0, 8)}</code>;
  if (format === "state")
    return <span className="badge">{text.replaceAll("_", " ")}</span>;
  return text;
}

function ContactForm({ path, onSaved }: { path: string; onSaved: () => void }) {
  const formKey = useRef("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const element = event.currentTarget;
    const form = new FormData(element);
    formKey.current ||= crypto.randomUUID();
    setBusy(true);
    setError("");
    try {
      await mutate(
        path,
        {
          display_name: form.get("display_name"),
          kind: form.get("kind"),
          email: form.get("email") || null,
          is_customer: form.has("is_customer"),
          is_supplier: form.has("is_supplier"),
        },
        "POST",
        { "Idempotency-Key": formKey.current },
      );
      formKey.current = "";
      element.reset();
      onSaved();
    } catch (error) {
      setError(errorText(error));
    } finally {
      setBusy(false);
    }
  }

  return (
    <details className="card workspace-create">
      <summary>Add contact</summary>
      <form
        onSubmit={save}
        onChange={() => {
          if (!busy) formKey.current = "";
        }}
      >
        <fieldset disabled={busy}>
          <label>
            Name
            <input name="display_name" required maxLength={160} />
          </label>
          <label>
            Type
            <select name="kind">
              <option value="organization">Organization</option>
              <option value="person">Person</option>
            </select>
          </label>
          <label>
            Email
            <input type="email" name="email" />
          </label>
          <div className="workspace-checkboxes">
            <label>
              <input type="checkbox" name="is_customer" /> Customer
            </label>
            <label>
              <input type="checkbox" name="is_supplier" /> Supplier
            </label>
          </div>
          <Notice message={error} error />
          <button>{busy ? "Saving…" : "Save contact"}</button>
        </fieldset>
      </form>
    </details>
  );
}

function RecordTable({
  id,
  collection,
  canCreate,
}: {
  id: string;
  collection: Collection;
  canCreate: boolean;
}) {
  const [response, setResponse] = useState<Page<RecordRow>>();
  const [error, setError] = useState("");
  const [offset, setOffset] = useState(0);
  const [revision, setRevision] = useState(0);
  const path = `organizations/${id}/${collection.path}`;

  useEffect(() => {
    const request = new AbortController();
    void api<Page<RecordRow>>(`${path}?limit=25&offset=${offset}`, {
      signal: request.signal,
    })
      .then((page) => {
        if (!request.signal.aborted) setResponse(page);
      })
      .catch((failure: unknown) => {
        if (!request.signal.aborted) setError(errorText(failure));
      });
    return () => request.abort();
  }, [path, offset, revision]);

  function go(next: number) {
    setResponse(undefined);
    setError("");
    setOffset(next);
  }

  return (
    <>
      {canCreate && (
        <ContactForm
          path={path}
          onSaved={() => {
            go(0);
            setRevision((version) => version + 1);
          }}
        />
      )}
      <section className="card workspace-records" aria-label={collection.title}>
        <div className="workspace-table-heading">
          <h2>{collection.title}</h2>
          {response && <span>{response.total} records</span>}
        </div>
        {error && <Notice message={error} error />}
        {!response && !error && <p role="status">Loading records…</p>}
        {response &&
          (response.items.length ? (
            <div className="table-scroll">
              <table>
                <thead>
                  <tr>
                    {collection.fields.map(([key, title]) => (
                      <th scope="col" key={key}>
                        {title}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {response.items.map((row) => (
                    <tr key={row.id}>
                      {collection.fields.map(([key, , format]) => (
                        <td key={key}>{cell(row[key], format)}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p>No {collection.title.toLowerCase()} yet.</p>
          ))}
        {response && response.total > 25 && (
          <div className="pager">
            <button
              className="quiet"
              disabled={offset === 0}
              onClick={() => go(offset - 25)}
            >
              Previous
            </button>
            <span>
              {offset + 1}–{offset + response.items.length} of {response.total}
            </span>
            <button
              className="quiet"
              disabled={offset + 25 >= response.total}
              onClick={() => go(offset + 25)}
            >
              Next
            </button>
          </div>
        )}
      </section>
    </>
  );
}

export function Workspace({
  id,
  email,
  area,
}: {
  id: string;
  email: string;
  area?: BusinessArea;
}) {
  const [settings, setSettings] = useState<OrganizationSettings>();
  const [error, setError] = useState("");
  const [tab, setTab] = useState(0);
  const config = area ? businessAreas[area] : undefined;
  const base = `/organizations/${id}`;

  useEffect(() => {
    const request = new AbortController();
    void api<OrganizationSettings>(`organizations/${id}/settings`, {
      signal: request.signal,
    })
      .then((result) => {
        if (!request.signal.aborted) setSettings(result);
      })
      .catch((failure: unknown) => {
        if (!request.signal.aborted) setError(errorText(failure));
      });
    return () => request.abort();
  }, [id]);

  const available =
    settings && (!config || settings.permissions.includes(config.permission));

  return (
    <Shell email={email}>
      <section className="page-heading workspace-heading">
        <Link
          className="back"
          href={area ? `${base}/workspace` : "/organizations"}
        >
          {area ? "Workspace" : "All organizations"}
        </Link>
        <h1>{config?.name ?? settings?.display_name ?? "Workspace"}</h1>
        {config && settings && <p>{settings.display_name}</p>}
        {settings && !config && <span className="badge">{settings.role}</span>}
      </section>
      <Notice message={error} error />
      {!settings && !error && <p role="status">Loading workspace…</p>}
      {settings && !available && (
        <Notice
          message="Your organization role does not grant access to this area."
          error
        />
      )}
      {available && config && (
        <>
          {config.collections.length > 1 && (
            <nav
              className="workspace-switcher"
              aria-label={`${config.name} views`}
            >
              {config.collections.map(({ title, path }, index) => (
                <button
                  className="quiet"
                  key={path}
                  type="button"
                  aria-pressed={index === tab}
                  onClick={() => setTab(index)}
                >
                  {title}
                </button>
              ))}
            </nav>
          )}
          <RecordTable
            id={id}
            key={config.collections[tab].path}
            collection={config.collections[tab]}
            canCreate={
              area === "contacts" &&
              settings.permissions.includes("contacts.write")
            }
          />
        </>
      )}
      {available && !config && (
        <section className="workspace-apps" aria-label="Workspace apps">
          {[
            ...Object.entries(businessAreas).map(([slug, details]) => ({
              ...details,
              path: `workspace/${slug}`,
            })),
            ...shortcuts,
          ]
            .filter((app) => settings.permissions.includes(app.permission))
            .map((app) => (
              <Link
                href={`${base}/${app.path}`}
                key={app.path}
                className="workspace-tile"
              >
                <span aria-hidden="true">{app.icon}</span>
                <div>
                  <h2>{app.name}</h2>
                  <p>{app.summary}</p>
                </div>
              </Link>
            ))}
        </section>
      )}
    </Shell>
  );
}
