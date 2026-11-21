"use client";

import Link from "next/link";
import { useEffect, useState, type FormEvent } from "react";
import { api, mutate, type Page } from "@/lib/platform";
import { Notice, Shell } from "./shell";

type DocumentRecord = {
  id: string;
  filename: string;
  state: "pending" | "ready" | "deleting";
};

type Evidence = {
  document_id: string;
  filename: string;
  ordinal: number;
  first_line: number;
  line_count: number;
  body: string;
};

type Answer = { excerpts: { quote: string; source: Evidence }[] };

function SourceLink({ endpoint, row }: { endpoint: string; row: Evidence }) {
  return (
    <a
      href={`/api/v1/${endpoint}/documents/${row.document_id}/chunks/${row.ordinal}`}
    >
      Open source citation
    </a>
  );
}

function errorMessage(error: unknown) {
  return error instanceof Error ? error.message : "Request failed";
}

export function DocumentsPage({ id, email }: { id: string; email: string }) {
  const endpoint = `organizations/${id}/knowledge`;
  const [page, setPage] = useState<Page<DocumentRecord>>();
  const [offset, setOffset] = useState(0);
  const [revision, setRevision] = useState(0);
  const [error, setError] = useState("");
  const [working, setWorking] = useState(false);
  const [evidence, setEvidence] = useState<Evidence[]>();
  const [searchQuery, setSearchQuery] = useState("");
  const [geminiAvailable, setGeminiAvailable] = useState(false);
  const [answer, setAnswer] = useState<Answer>();

  useEffect(() => {
    const controller = new AbortController();
    void api<{ available: boolean }>(`organizations/${id}/analytics/analyst`, {
      signal: controller.signal,
    })
      .then((data) => {
        if (!controller.signal.aborted) setGeminiAvailable(data.available);
      })
      .catch(() => {});
    return () => controller.abort();
  }, [id]);

  useEffect(() => {
    const controller = new AbortController();
    void api<Page<DocumentRecord>>(`${endpoint}/documents?offset=${offset}`, {
      signal: controller.signal,
    })
      .then((data) => {
        if (!controller.signal.aborted) setPage(data);
      })
      .catch((failure: unknown) => {
        if (!controller.signal.aborted) {
          setPage(undefined);
          setError(errorMessage(failure));
        }
      });
    return () => controller.abort();
  }, [endpoint, offset, revision]);

  async function run(action: () => Promise<void>) {
    setWorking(true);
    setError("");
    try {
      await action();
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setWorking(false);
    }
  }

  async function upload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const file = new FormData(form).get("document");
    if (!(file instanceof File) || file.size === 0 || file.size > 8192) {
      setError("Choose a UTF-8 text file of 1–8192 bytes.");
      return;
    }
    await run(async () => {
      const bytes = await file.arrayBuffer();
      const text = new TextDecoder("utf-8", {
        fatal: true,
        ignoreBOM: true,
      }).decode(bytes);
      const payload = { filename: file.name, text };
      const wire = new TextEncoder().encode(JSON.stringify(payload));
      if (wire.length > 16384)
        throw new Error("The encoded upload exceeds 16 KB.");
      const hash = await crypto.subtle.digest("SHA-256", wire);
      const fingerprint = Array.from(new Uint8Array(hash), (part) =>
        part.toString(16).padStart(2, "0"),
      ).join("");
      const storageKey = `busiimu:document:${id}:${fingerprint}`;
      const key = sessionStorage.getItem(storageKey) ?? crypto.randomUUID();
      sessionStorage.setItem(storageKey, key);
      try {
        await mutate(`${endpoint}/documents`, payload, "POST", {
          "Idempotency-Key": key,
        });
        sessionStorage.removeItem(storageKey);
        form.reset();
        setOffset(0);
      } finally {
        setRevision((value) => value + 1);
      }
    });
  }

  async function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const query = String(new FormData(event.currentTarget).get("query"));
    setEvidence(undefined);
    setAnswer(undefined);
    await run(async () => {
      setEvidence(
        await api<Evidence[]>(
          `${endpoint}/search?${new URLSearchParams({ q: query })}`,
        ),
      );
      setSearchQuery(query);
    });
  }

  function selectExcerpts() {
    setAnswer(undefined);
    void run(async () => {
      setAnswer(
        await mutate<Answer>(`${endpoint}/answers`, { q: searchQuery }),
      );
    });
  }

  function remove(document: DocumentRecord) {
    if (!window.confirm(`Remove ${document.filename} from storage and search?`))
      return;
    setEvidence(undefined);
    setAnswer(undefined);
    void run(async () => {
      try {
        await mutate(
          `${endpoint}/documents/${document.id}`,
          undefined,
          "DELETE",
        );
      } finally {
        setOffset(0);
        setRevision((value) => value + 1);
      }
    });
  }

  return (
    <Shell email={email}>
      <section className="page-heading">
        <Link className="back" href={`/organizations/${id}/settings`}>
          ← Organization settings
        </Link>
        <h1>Documents</h1>
      </section>
      <Notice message={error} error />
      {page && (
        <>
          <div className="settings-grid">
            <form className="card" onSubmit={upload}>
              <h2>Upload a document</h2>
              <label>
                UTF-8 plain text, up to 8 KB
                <input
                  type="file"
                  name="document"
                  accept=".txt,text/plain"
                  required
                />
              </label>
              <button disabled={working}>Scan and upload</button>
            </form>
            <form className="card" onSubmit={search}>
              <h2>Search documents</h2>
              <label>
                Search terms
                <input name="query" type="search" maxLength={200} required />
              </label>
              <button disabled={working}>Search</button>
            </form>
          </div>
          {evidence && (
            <section className="card" aria-live="polite">
              <h2>Search results</h2>
              {geminiAvailable && evidence.length > 0 && (
                <>
                  <p>
                    This demo sends up to three matching synthetic passages to
                    Gemini.
                  </p>
                  <button disabled={working} onClick={selectExcerpts}>
                    Find cited excerpts with Gemini
                  </button>
                </>
              )}
              {evidence.length === 0 && <p>No matching passages.</p>}
              {evidence.map((row) => (
                <article key={`${row.document_id}/${row.ordinal}`}>
                  <h3>
                    {row.filename} · lines {row.first_line}–
                    {row.first_line + row.line_count - 1}
                  </h3>
                  <p
                    style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}
                  >
                    {row.body}
                  </p>
                  <SourceLink endpoint={endpoint} row={row} />
                </article>
              ))}
            </section>
          )}
          {answer && (
            <section className="card" aria-live="polite">
              <h2>Gemini excerpts</h2>
              {answer.excerpts.length === 0 && (
                <p>No excerpts were selected.</p>
              )}
              {answer.excerpts.map(({ quote, source }) => (
                <article key={`${source.document_id}/${source.ordinal}`}>
                  <h3>
                    {source.filename} · lines {source.first_line}–
                    {source.first_line + source.line_count - 1}
                  </h3>
                  <blockquote
                    style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}
                  >
                    {quote}
                  </blockquote>
                  <SourceLink endpoint={endpoint} row={source} />
                </article>
              ))}
            </section>
          )}
          <section className="card">
            <h2>Document library</h2>
            {!page.items.length && <p>No documents on this page.</p>}
            <ul>
              {page.items.map((document) => (
                <li key={document.id}>
                  <span>
                    {document.filename} · {document.state}
                  </span>
                  {document.state !== "pending" && (
                    <button
                      className="quiet"
                      disabled={working}
                      onClick={() => remove(document)}
                    >
                      {document.state === "deleting"
                        ? "Retry deletion"
                        : "Remove"}
                    </button>
                  )}
                  {document.state === "pending" && (
                    <small>Upload the same file again to resume.</small>
                  )}
                </li>
              ))}
            </ul>
            {page.total > page.limit && (
              <div className="pager">
                <button
                  className="quiet"
                  disabled={!offset || working}
                  onClick={() => setOffset(offset - page.limit)}
                >
                  Previous
                </button>
                <button
                  className="quiet"
                  disabled={offset + page.limit >= page.total || working}
                  onClick={() => setOffset(offset + page.limit)}
                >
                  Next
                </button>
              </div>
            )}
          </section>
        </>
      )}
    </Shell>
  );
}
