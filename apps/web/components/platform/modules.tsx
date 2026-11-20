"use client";

import { useCallback, useState } from "react";
import {
  api,
  ApiError,
  type OrganizationSettings,
  type Page,
  type Session,
} from "@/lib/platform";
import {
  type Installation,
  messageFor,
  moduleLabel,
  notesModule,
  notesRead,
  stateLabel,
} from "@/lib/modules";
import { ModuleShell, useModuleView } from "./module-shell";
import { LifecycleForm } from "./module-lifecycle";
import { Operations } from "./module-operations";
import { Notice } from "./shell";

type Package = { name: string; version: string };

export function ModulesPage({ id, session }: { id: string; session: Session }) {
  const base = `organizations/${id}`;
  const [operationId, setOperationId] = useState("");
  const [operationRefresh, setOperationRefresh] = useState(0);
  const load = useCallback(
    async (signal: AbortSignal) => {
      const organization = await api<OrganizationSettings>(`${base}/settings`, {
        signal,
      });
      const [catalogue, first] = await Promise.all([
        api<{ packages: Package[] }>("module-catalogue", { signal }),
        api<Page<Installation>>(`${base}/modules?limit=100`, { signal }),
      ]);
      const items = [...first.items];
      for (
        let offset = first.limit;
        offset < first.total;
        offset += first.limit
      ) {
        const page = await api<Page<Installation>>(
          `${base}/modules?limit=100&offset=${offset}`,
          { signal },
        );
        items.push(...page.items);
      }
      return { organization, items, packages: catalogue.packages };
    },
    [base],
  );
  const { data, loading, error, refresh } = useModuleView(load);
  const canManage = data?.organization.permissions.includes(
    "platform.module.manage",
  );
  const current = new Map(data?.items.map((item) => [item.module_name, item]));
  const names = [
    ...new Set([
      ...(data?.packages.map((pkg) => pkg.name) ?? []),
      ...current.keys(),
    ]),
  ].sort();
  const notes =
    current.get(notesModule)?.effective_capabilities.includes(notesRead) ??
    false;

  function changed(id?: string) {
    if (id) setOperationId(id);
    setOperationRefresh((value) => value + 1);
    refresh();
  }

  return (
    <ModuleShell
      id={id}
      session={session}
      organization={data?.organization}
      notes={notes}
      view="modules"
    >
      <Notice error message={error ? messageFor(error) : ""} />
      {!data && loading && <p role="status">Loading modules…</p>}
      {data && (
        <>
          <div className="toolbar">
            <h2>Module catalogue</h2>
            <button className="quiet" disabled={loading} onClick={refresh}>
              Refresh modules
            </button>
          </div>
          {names.length === 0 && <p>No modules are available.</p>}
          <div className="module-stack">
            {names.map((name) => {
              const installation = current.get(name);
              const versions = data.packages
                .filter((pkg) => pkg.name === name)
                .map((pkg) => pkg.version);
              return (
                <section className="card" key={name}>
                  <h3>{moduleLabel(name)}</h3>
                  <p>
                    State:{" "}
                    {installation
                      ? stateLabel(installation.state)
                      : "Available to install"}
                  </p>
                  {installation?.version && (
                    <p>Installed version: {installation.version}</p>
                  )}
                  {versions.length > 0 && (
                    <p>Available versions: {versions.join(", ")}</p>
                  )}
                  {installation?.version && !installation.supported && (
                    <Notice
                      error
                      message="The installed release is unavailable in this deployment."
                    />
                  )}
                  {canManage && (
                    <LifecycleForm
                      base={base}
                      name={name}
                      versions={versions}
                      installation={installation}
                      onChange={changed}
                    />
                  )}
                </section>
              );
            })}
          </div>
          {canManage && (
            <Operations
              base={base}
              selected={operationId}
              onSelect={setOperationId}
              revision={operationRefresh}
              onRestore={() => changed()}
            />
          )}
        </>
      )}
      {!loading &&
        Boolean(error) &&
        !(
          error instanceof ApiError && [401, 403, 404].includes(error.status)
        ) && (
          <button className="quiet" onClick={refresh}>
            Retry loading modules
          </button>
        )}
    </ModuleShell>
  );
}
