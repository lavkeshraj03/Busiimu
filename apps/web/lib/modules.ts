import { api, ApiError } from "./platform";

export const notesModule = "workspace_notes";
export const notesRead = "workspace_notes.notes.list";
export const notesCreate = "workspace_notes.notes.create";

export type Installation = {
  module_name: string;
  version: string | null;
  state: string;
  revision: number;
  supported: boolean;
  effective_capabilities: string[];
};

export type Action =
  "install" | "configure" | "activate" | "suspend" | "update" | "uninstall";

type Configuration = Record<string, string | number | boolean | null>;

export type Command = {
  action: Action;
  module_name: string;
  target_version?: string;
  configuration?: Configuration;
  confirm_retained_data?: true;
};

export type Plan = {
  plan_hash: string;
  release_fingerprint: string;
  expected_revision: number;
  setup_order: string[];
  items: {
    name: string;
    version: string;
    configuration: Configuration;
    locks: { name: string; version: string; kind: string }[];
  }[];
};

export type Operation = {
  id: string;
  target: string;
  action: Action | "recover";
  status: string;
  revision: number;
  deadline: string;
  created_at: string;
  recovered_by: string | null;
  parent_id: string | null;
  result: {
    state?: string;
    restorations?: { module_name: string; state: string; reason?: string }[];
  } | null;
};

export function moduleLabel(name: string) {
  return name === notesModule ? "Workspace Notes" : name.replaceAll("_", " ");
}

export function stateLabel(state: string) {
  return state[0] + state.slice(1).toLowerCase();
}

export const actionLabel: Record<Action | "recover", string> = {
  install: "Install",
  configure: "Configure",
  activate: "Activate",
  suspend: "Suspend",
  update: "Update",
  uninstall: "Uninstall",
  recover: "Recover",
};

export function moduleStatus(base: string, signal: AbortSignal) {
  return api<Installation>(`${base}/modules/${notesModule}`, { signal }).catch(
    (error: unknown) => {
      if (error instanceof ApiError && error.status === 404) return null;
      throw error;
    },
  );
}

export function messageFor(error: unknown) {
  return error instanceof ApiError
    ? error.message
    : "Connection interrupted. Try again.";
}

export function uncertain(error: unknown) {
  return (
    !(error instanceof ApiError) ||
    error.status >= 500 ||
    Boolean(error.operationId)
  );
}
