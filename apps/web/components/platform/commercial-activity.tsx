"use client";

import Link from "next/link";
import { useEffect, useState, type FormEvent } from "react";
import { api } from "@/lib/platform";
import { DailyReportTable, type DailyActivity } from "./daily-report";
import { Notice, Shell } from "./shell";

type Range = { from: string; to: string };
type State =
  | { status: "loading" }
  | { status: "ready"; report: DailyActivity }
  | { status: "error"; message: string };

export function CommercialActivity({
  id,
  email,
  initialRange,
}: {
  id: string;
  email: string;
  initialRange: Range;
}) {
  const [range, setRange] = useState(initialRange);
  const [state, setState] = useState<State>({ status: "loading" });

  useEffect(() => {
    const controller = new AbortController();
    const query = new URLSearchParams({
      from_date: range.from,
      to_date: range.to,
    });
    void api<DailyActivity>(
      `organizations/${id}/analytics/commercial-daily?${query}`,
      {
        signal: controller.signal,
      },
    )
      .then((report) => {
        if (!controller.signal.aborted) setState({ status: "ready", report });
      })
      .catch((error: unknown) => {
        if (!controller.signal.aborted)
          setState({
            status: "error",
            message: error instanceof Error ? error.message : "Request failed",
          });
      });
    return () => controller.abort();
  }, [id, range]);

  function apply(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    setState({ status: "loading" });
    setRange({
      from: String(values.get("from")),
      to: String(values.get("to")),
    });
  }

  return (
    <Shell email={email}>
      <section className="page-heading">
        <Link className="back" href={`/organizations/${id}/settings`}>
          ← Organization settings
        </Link>
        <h1>Commercial activity</h1>
      </section>
      <form className="card report-filters" onSubmit={apply}>
        <label>
          From date (UTC)
          <input
            type="date"
            name="from"
            defaultValue={initialRange.from}
            required
          />
        </label>
        <label>
          To date (UTC)
          <input
            type="date"
            name="to"
            defaultValue={initialRange.to}
            required
          />
        </label>
        <button>Update report</button>
      </form>
      {state.status === "loading" && <p role="status">Loading report…</p>}
      {state.status === "error" && <Notice message={state.message} error />}
      {state.status === "ready" && (
        <section className="card">
          <h2>
            {state.report.from_date} to {state.report.to_date}
          </h2>
          <DailyReportTable report={state.report} />
        </section>
      )}
    </Shell>
  );
}
