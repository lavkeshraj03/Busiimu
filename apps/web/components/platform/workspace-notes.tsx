"use client";

import { useCallback, useState, type FormEvent } from "react";
import {
  api,
  mutate,
  type OrganizationSettings,
  type Page,
  type Session,
} from "@/lib/platform";
import {
  messageFor,
  moduleStatus,
  notesCreate,
  notesRead,
  uncertain,
} from "@/lib/modules";
import { ModuleFeedback, ModuleShell, useModuleView } from "./module-shell";
import { Notice } from "./shell";

type Note = {
  id: string;
  title: string;
  body: string;
  created_at: string;
  category?: string;
};
type Draft = { title: string; body: string };
const pageSize = 25;

export function WorkspaceNotesPage({
  id,
  session,
}: {
  id: string;
  session: Session;
}) {
  const base = `organizations/${id}`;
  const path = `${base}/workspace-notes`;
  const [offset, setOffset] = useState(0);
  const load = useCallback(
    async (signal: AbortSignal) => {
      const organization = await api<OrganizationSettings>(`${base}/settings`, {
        signal,
      });
      const installation = await moduleStatus(base, signal);
      const capabilities = installation?.effective_capabilities ?? [];
      if (!capabilities.includes(notesRead)) return { organization };
      const notes = await api<Page<Note>>(
        `${path}?limit=${pageSize}&offset=${offset}`,
        { signal },
      );
      return {
        organization,
        notes,
        canCreate: capabilities.includes(notesCreate),
      };
    },
    [base, offset, path],
  );
  const { data, loading, error, refresh } = useModuleView(load);
  const notes = data?.notes;

  return (
    <ModuleShell
      id={id}
      session={session}
      organization={data?.organization}
      notes={Boolean(notes)}
      view="workspace-notes"
    >
      <Notice error message={error ? messageFor(error) : ""} />
      {!data && loading && <p role="status">Loading Workspace Notes…</p>}
      {data && !notes && (
        <Notice
          error
          message="Workspace Notes is unavailable for this organization."
        />
      )}
      <div className="toolbar">
        {notes && <h2>Notes</h2>}
        <button className="quiet" onClick={refresh} disabled={loading}>
          Refresh notes
        </button>
      </div>
      {notes && (
        <>
          {data.canCreate && (
            <NoteForm
              path={path}
              onChange={(created) => {
                if (created) setOffset(0);
                refresh();
              }}
            />
          )}
          {notes.items.length === 0 && <p>No notes on this page.</p>}
          <div className="module-stack">
            {notes.items.map((note) => (
              <article className="card note-card" key={note.id}>
                <h3>{note.title}</h3>
                <p className="helper">
                  <time dateTime={note.created_at}>
                    {new Date(note.created_at).toLocaleString()}
                  </time>
                  {note.category && ` · ${note.category}`}
                </p>
                {note.body && <p className="note-body">{note.body}</p>}
              </article>
            ))}
          </div>
          {(notes.offset > 0 || notes.total > notes.limit) && (
            <div className="pager">
              <button
                className="quiet"
                disabled={!notes.offset || loading}
                onClick={() => setOffset(notes.offset - pageSize)}
              >
                Previous notes
              </button>
              <span>
                {notes.offset + 1}–
                {Math.min(notes.offset + notes.limit, notes.total)} of{" "}
                {notes.total}
              </span>
              <button
                className="quiet"
                disabled={notes.offset + notes.limit >= notes.total || loading}
                onClick={() => setOffset(notes.offset + pageSize)}
              >
                More notes
              </button>
            </div>
          )}
        </>
      )}
    </ModuleShell>
  );
}

function NoteForm({
  path,
  onChange,
}: {
  path: string;
  onChange: (created: boolean) => void;
}) {
  const [draft, setDraft] = useState<Draft>({ title: "", body: "" });
  const [retryKey, setRetryKey] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  async function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const key = retryKey || crypto.randomUUID();
    setBusy(true);
    setError("");
    setMessage("");
    try {
      await mutate(path, draft, "POST", { "Idempotency-Key": key });
      setRetryKey("");
      setDraft({ title: "", body: "" });
      setMessage("Note created.");
      onChange(true);
    } catch (failure) {
      setRetryKey(uncertain(failure) ? key : "");
      setError(messageFor(failure));
      onChange(false);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="card module-form" onSubmit={create}>
      <h3>New note</h3>
      <ModuleFeedback error={error} message={message} />
      <label>
        Title
        <input
          required
          maxLength={120}
          disabled={busy || Boolean(retryKey)}
          value={draft.title}
          onChange={(event) =>
            setDraft({ ...draft, title: event.target.value })
          }
        />
      </label>
      <label>
        Body
        <textarea
          rows={5}
          maxLength={2000}
          disabled={busy || Boolean(retryKey)}
          value={draft.body}
          onChange={(event) => setDraft({ ...draft, body: event.target.value })}
        />
      </label>
      <div className="actions">
        <button disabled={busy}>
          {retryKey ? "Retry same note" : "Create note"}
        </button>
      </div>
    </form>
  );
}
