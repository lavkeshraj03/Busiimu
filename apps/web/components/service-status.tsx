"use client";
import { useEffect, useState } from "react";
import { checkReadiness, type ConnectionState } from "@/lib/readiness";

export function ServiceStatus() {
  const [state, setState] = useState<ConnectionState>("checking");
  const [attempt, setAttempt] = useState(0);
  const baseUrl =
    process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000";
  useEffect(() => {
    const controller = new AbortController();
    void checkReadiness(baseUrl, controller.signal).then((result) => {
      if (!controller.signal.aborted) setState(result);
    });
    return () => controller.abort();
  }, [attempt, baseUrl]);
  const labels = {
    checking: "Checking connection…",
    ready: "Platform is ready",
    unavailable: "Platform is unavailable",
  };
  return (
    <div className={`service-status ${state}`}>
      <p role="status" aria-live="polite">
        <span className="status-dot" aria-hidden="true" />
        {labels[state]}
      </p>
      <p className="connection-note">
        {state === "ready"
          ? "The API can reach PostgreSQL and Redis, and the baseline migration is applied."
          : state === "checking"
            ? "Contacting the local Platform API."
            : "Start the local services and apply migrations, then check again."}
      </p>
      <button
        type="button"
        disabled={state === "checking"}
        onClick={() => {
          setState("checking");
          setAttempt((value) => value + 1);
        }}
      >
        Check again <span aria-hidden="true">↗</span>
      </button>
      <a
        className="api-link"
        href={`${baseUrl}/api/v1/docs`}
        target="_blank"
        rel="noreferrer"
      >
        Open API documentation ↗
      </a>
    </div>
  );
}
