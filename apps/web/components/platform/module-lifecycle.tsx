"use client";

import { useState, type FormEvent } from "react";
import { api, mutate, ApiError } from "@/lib/platform";
import {
  type Action,
  type Command,
  type Installation,
  type Plan,
  actionLabel,
  messageFor,
  moduleLabel,
  notesModule,
  stateLabel,
  uncertain,
} from "@/lib/modules";
import { ModuleFeedback } from "./module-shell";

type Settings = { configuration: Command["configuration"]; revision: number };
type Reviewed = { command: Command; plan: Plan; key: string; retry: boolean };

export function LifecycleForm({
  base,
  name,
  versions,
  installation,
  onChange,
}: {
  base: string;
  name: string;
  versions: string[];
  installation?: Installation;
  onChange: (operationId?: string) => void;
}) {
  const state = installation?.state;
  const inactive = state === "INSTALLED" || state === "SUSPENDED";
  const reinstall = state === "UNINSTALLED" && Boolean(installation?.version);
  const actions: Action[] = [];
  if ((!state || state === "UNINSTALLED") && versions.length)
    actions.push("install");
  if (inactive && installation?.supported) {
    actions.push("activate");
    if (name === notesModule) actions.push("configure");
    if (
      name === notesModule &&
      installation.version === "0.1.0" &&
      versions.includes("0.2.0")
    )
      actions.push("update");
    actions.push("uninstall");
  }
  if (state === "ACTIVE" && installation?.supported) actions.push("suspend");

  const [action, setAction] = useState<Action>();
  const [settings, setSettings] = useState<Settings>();
  const [review, setReview] = useState<Reviewed>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [reauth, setReauth] = useState(false);

  const label = (value: Action) =>
    value === "install" && reinstall ? "Reinstall" : actionLabel[value];
  const requiresPassword = action === "update" || action === "uninstall";
  const validSelection = action && actions.includes(action);

  async function select(value: Action) {
    setAction(value);
    setSettings(undefined);
    setReview(undefined);
    setError("");
    setMessage("");
    setReauth(false);
    if (value !== "configure") return;
    setBusy(true);
    try {
      setSettings(await api<Settings>(`${base}/modules/${name}/configuration`));
    } catch (failure) {
      setAction(undefined);
      setError(messageFor(failure));
      onChange();
    } finally {
      setBusy(false);
    }
  }

  async function preview(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!action || busy) return;
    const form = event.currentTarget;
    const fields = new FormData(form);
    const password = fields.get("password");
    const command: Command = { action, module_name: name };
    if (action === "install" && !reinstall)
      command.target_version = String(fields.get("version"));
    if (action === "update") command.target_version = "0.2.0";
    if (action === "uninstall") command.confirm_retained_data = true;
    if (action === "configure") {
      command.configuration = {
        maximum_body_length: Number(fields.get("maximum_body_length")),
      };
      const category = fields.get("default_category");
      if (category) command.configuration.default_category = String(category);
    }
    setBusy(true);
    setError("");
    try {
      if (password) await mutate("auth/reauthentication", { password });
      const plan = await mutate<Plan>(`${base}/module-plans`, command);
      if (
        action === "configure" &&
        plan.expected_revision !== settings?.revision
      ) {
        setAction(undefined);
        setError(
          "Configuration changed. Open Configure again to load the latest settings.",
        );
        onChange();
        return;
      }
      setReview({ command, plan, key: crypto.randomUUID(), retry: false });
    } catch (failure) {
      setError(messageFor(failure));
      onChange();
    } finally {
      const input = form.elements.namedItem("password");
      if (input instanceof HTMLInputElement) input.value = "";
      setBusy(false);
    }
  }

  async function execute(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!review || busy) return;
    const password = new FormData(event.currentTarget).get("password");
    setBusy(true);
    setError("");
    try {
      if (password) await mutate("auth/reauthentication", { password });
      const { plan_hash, release_fingerprint, expected_revision } = review.plan;
      const result = await mutate<{ operation_id: string; state: string }>(
        `${base}/module-operations`,
        {
          ...review.command,
          plan_hash,
          release_fingerprint,
          expected_revision,
        },
        "POST",
        { "Idempotency-Key": review.key },
      );
      setAction(undefined);
      setReview(undefined);
      setMessage(
        `Operation completed. Module state: ${stateLabel(result.state)}.`,
      );
      onChange(result.operation_id);
    } catch (failure) {
      const id = failure instanceof ApiError ? failure.operationId : undefined;
      if (id) {
        setAction(undefined);
        setReview(undefined);
      } else if (
        failure instanceof ApiError &&
        requiresPassword &&
        failure.message === "Recent authentication required"
      ) {
        setReauth(true);
      } else if (uncertain(failure) || (password && reauth)) {
        setReview({ ...review, retry: true });
      } else {
        setAction(undefined);
        setReview(undefined);
      }
      setError(messageFor(failure));
      onChange(id);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <ModuleFeedback error={error} message={message} />
      <div className="actions">
        {actions.map((value) => (
          <button
            key={value}
            className="quiet"
            disabled={busy || Boolean(review)}
            onClick={() => void select(value)}
          >
            {label(value)}
          </button>
        ))}
      </div>
      {validSelection && !review && (action !== "configure" || settings) && (
        <form className="module-form" onSubmit={preview} key={action}>
          <h4>
            {label(action)} {moduleLabel(name)}
          </h4>
          {action === "install" && !reinstall && (
            <label>
              Version
              <select name="version">
                {versions.map((version) => (
                  <option key={version}>{version}</option>
                ))}
              </select>
            </label>
          )}
          {action === "configure" && (
            <>
              <label>
                Maximum note body length
                <input
                  type="number"
                  name="maximum_body_length"
                  min={1}
                  max={2000}
                  required
                  defaultValue={Number(
                    settings?.configuration?.maximum_body_length,
                  )}
                />
              </label>
              {typeof settings?.configuration?.default_category ===
                "string" && (
                <label>
                  Default category
                  <select
                    name="default_category"
                    defaultValue={settings.configuration.default_category}
                  >
                    <option value="general">General</option>
                    <option value="project">Project</option>
                  </select>
                </label>
              )}
            </>
          )}
          {action === "update" && (
            <p>
              Update to 0.2.0 and categorize existing notes using the default
              category.
            </p>
          )}
          {action === "uninstall" && (
            <>
              <p>
                Uninstalling removes access. Notes, configuration and history
                are retained.
              </p>
              <label className="module-checkbox">
                <input type="checkbox" required /> I understand that data will
                be retained.
              </label>
            </>
          )}
          {requiresPassword && <PasswordField />}
          <div className="actions">
            <button disabled={busy}>
              Preview {label(action).toLowerCase()}
            </button>
            <button
              className="quiet"
              type="button"
              disabled={busy}
              onClick={() => setAction(undefined)}
            >
              Cancel
            </button>
          </div>
        </form>
      )}
      {review && (
        <form className="module-form" onSubmit={execute}>
          <h4>Review {label(review.command.action).toLowerCase()}</h4>
          {review.command.action === "install" && (
            <p>
              The module will be installed inactive. Activate it when you are
              ready to grant access.
            </p>
          )}
          {review.command.action === "uninstall" && (
            <p>Access will be removed and existing data will be retained.</p>
          )}
          {review.command.action === "suspend" && (
            <p>Users will lose access until the module is activated again.</p>
          )}
          {review.plan.setup_order.length > 0 && (
            <p>
              Dependency order:{" "}
              {review.plan.setup_order.map(moduleLabel).join(" → ")}
            </p>
          )}
          {review.plan.items.map((item) => (
            <div key={item.name}>
              <strong>
                {moduleLabel(item.name)} {item.version}
              </strong>
              <p>
                {item.locks.length
                  ? item.locks
                      .map(
                        (lock) =>
                          `${moduleLabel(lock.name)} ${lock.version} (${lock.kind})`,
                      )
                      .join(", ")
                  : "No pinned dependencies."}
              </p>
              {review.command.action !== "uninstall" &&
                typeof item.configuration.maximum_body_length === "number" && (
                  <p>
                    Maximum note body length:{" "}
                    {item.configuration.maximum_body_length}
                    {item.configuration.default_category &&
                      ` · Default category: ${item.configuration.default_category}`}
                  </p>
                )}
            </div>
          ))}
          {reauth && <PasswordField />}
          <div className="actions">
            <button disabled={busy}>
              {review.retry
                ? "Retry same command"
                : `Confirm ${label(review.command.action).toLowerCase()}`}
            </button>
            <button
              className="quiet"
              type="button"
              disabled={busy || review.retry}
              onClick={() => {
                setReview(undefined);
                setAction(undefined);
                setReauth(false);
              }}
            >
              Cancel preview
            </button>
          </div>
        </form>
      )}
    </>
  );
}

function PasswordField() {
  return (
    <label>
      Confirm your current password
      <input
        name="password"
        type="password"
        autoComplete="current-password"
        required
        maxLength={128}
      />
    </label>
  );
}
