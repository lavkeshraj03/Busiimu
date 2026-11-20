"use client";

import { useCallback, useState } from "react";
import { api, mutate } from "@/lib/platform";
import {
  actionLabel,
  messageFor,
  moduleLabel,
  type Operation,
  stateLabel,
  uncertain,
} from "@/lib/modules";
import { ModuleFeedback, useModuleView } from "./module-shell";
import { Notice } from "./shell";

const pageSize = 25;

export function Operations({
  base,
  selected,
  onSelect,
  revision,
  onRestore,
}: {
  base: string;
  selected: string;
  onSelect: (id: string) => void;
  revision: number;
  onRestore: () => void;
}) {
  const [offset, setOffset] = useState(0);
  const load = useCallback(
    async (signal: AbortSignal) => {
      // A mutation refreshes both the list and the selected receipt.
      const path = `${base}/module-operations`;
      const [history, detail] = await Promise.all([
        api<{ items: Operation[] }>(
          `${path}?limit=${pageSize}&offset=${offset}`,
          { signal },
        ),
        selected
          ? api<Operation>(`${path}/${selected}`, { signal })
          : undefined,
      ]);
      return {
        history: history.items,
        detail,
        selected,
        revision,
        checkedAt: Date.now(),
      };
    },
    [base, offset, selected, revision],
  );
  const { data, error, loading, refresh } = useModuleView(load);
  const detail = data?.selected === selected ? data?.detail : undefined;

  return (
    <section className="card module-history">
      <div className="toolbar">
        <h2>Operation history</h2>
        <button className="quiet" onClick={refresh} disabled={loading}>
          Refresh operations
        </button>
      </div>
      <Notice error message={error ? messageFor(error) : ""} />
      {!data && loading && <p role="status">Loading operations…</p>}
      {data && (
        <>
          {data.history.length === 0 && <p>No operations on this page.</p>}
          <ul>
            {data.history.map((op) => (
              <li key={op.id}>
                <span>
                  {actionLabel[op.action]} · {moduleLabel(op.target)} ·{" "}
                  {stateLabel(op.status)}
                </span>
                <button
                  className="quiet"
                  onClick={() => onSelect(op.id)}
                  aria-pressed={selected === op.id}
                >
                  View {actionLabel[op.action].toLowerCase()} operation
                </button>
              </li>
            ))}
          </ul>
          {(offset > 0 || data.history.length === pageSize) && (
            <div className="pager">
              <button
                className="quiet"
                disabled={!offset || loading}
                onClick={() => setOffset(offset - pageSize)}
              >
                Previous operations
              </button>
              <button
                className="quiet"
                disabled={data.history.length < pageSize || loading}
                onClick={() => setOffset(offset + pageSize)}
              >
                More operations
              </button>
            </div>
          )}
        </>
      )}
      {data && detail && (
        <OperationDetail
          key={detail.id}
          base={base}
          operation={detail}
          checkedAt={data.checkedAt}
          onRestore={onRestore}
        />
      )}
    </section>
  );
}

function OperationDetail({
  base,
  operation,
  checkedAt,
  onRestore,
}: {
  base: string;
  operation: Operation;
  checkedAt: number;
  onRestore: () => void;
}) {
  const [pending, setPending] = useState<{ key: string; revision: number }>();
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const deadline = new Date(operation.deadline);
  const overdue =
    operation.status === "PENDING" && deadline.getTime() <= checkedAt;
  const recoverable =
    !operation.recovered_by && (operation.status === "FAILED" || overdue);

  async function restore() {
    if (busy) return;
    const request = pending ?? {
      key: crypto.randomUUID(),
      revision: operation.revision,
    };
    setBusy(true);
    setError("");
    setMessage("");
    try {
      await mutate(
        `${base}/module-operations/${operation.id}/recoveries`,
        { decision: "restore", expected_revision: request.revision },
        "POST",
        { "Idempotency-Key": request.key },
      );
      setPending(undefined);
      setConfirm(false);
      setMessage(
        "Recovery completed. Review the module state before starting a new command.",
      );
    } catch (failure) {
      setPending(uncertain(failure) ? request : undefined);
      setError(messageFor(failure));
    } finally {
      setBusy(false);
      onRestore();
    }
  }

  return (
    <div className="module-form" aria-label="Operation details">
      <h3>
        {actionLabel[operation.action]} {moduleLabel(operation.target)}
      </h3>
      <p>
        Status: {stateLabel(operation.status)} ·{" "}
        {new Date(operation.created_at).toLocaleString()}
      </p>
      {operation.status === "PENDING" && (
        <p>
          Recovery becomes available after {deadline.toLocaleString()} if the
          operation is still pending. Refresh to check its status.
        </p>
      )}
      {operation.recovered_by && <p>This operation has a linked recovery.</p>}
      {operation.result?.state && (
        <p>Resulting state: {stateLabel(operation.result.state)}</p>
      )}
      {operation.result?.restorations?.map((item) => (
        <p key={item.module_name}>
          {moduleLabel(item.module_name)}: {stateLabel(item.state)}
          {item.reason && " · Activation requirements are currently unmet."}
        </p>
      ))}
      <ModuleFeedback error={error} message={message} />
      {(recoverable || pending) &&
        (confirm ? (
          <>
            <p>
              Restore the previous installation state and close this operation.
              You can start a new command after recovery.
            </p>
            <div className="actions">
              <button disabled={busy} onClick={() => void restore()}>
                {pending ? "Retry same recovery" : "Confirm recovery"}
              </button>
              <button
                className="quiet"
                disabled={busy || Boolean(pending)}
                onClick={() => setConfirm(false)}
              >
                Cancel
              </button>
            </div>
          </>
        ) : (
          <button onClick={() => setConfirm(true)}>Restore installation</button>
        ))}
    </div>
  );
}
