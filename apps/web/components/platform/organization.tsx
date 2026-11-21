"use client";
import { navigateFresh } from "@/lib/platform";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  api,
  mutate,
  type OrganizationSettings,
  type Page,
  type Session,
} from "@/lib/platform";
import { Notice, Shell } from "./shell";
type Member = { id: string; email: string; role: string; status: string };
type Invitation = {
  id: string;
  email: string;
  role: string;
  expires_at: string;
  revoked_at: string | null;
  accepted_at: string | null;
};
type Event = {
  id: string;
  action: string;
  actor_id: string;
  resource_id: string;
  outcome: string;
  created_at: string;
  request_id: string;
};
export function OrganizationPage({
  session,
  id,
  view,
}: {
  session: Session;
  id: string;
  view: "settings" | "members" | "audit";
}) {
  const base = `organizations/${id}`;
  const [settings, setSettings] = useState<OrganizationSettings | null>(null);
  const [members, setMembers] = useState<Page<Member> | null>(null);
  const [invitations, setInvitations] = useState<Page<Invitation> | null>(null);
  const [events, setEvents] = useState<Page<Event> | null>(null);
  const [message, setMessage] = useState("");
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [page, setPage] = useState(0);
  const [invitePage, setInvitePage] = useState(0);
  const inviteKey = useRef("");
  const transferKeys = useRef<Record<string, string>>({});
  const transferDialog = useRef<HTMLDialogElement>(null);
  const [transferTarget, setTransferTarget] = useState<Member | null>(null);
  const load = useCallback(async () => {
    const current = await api<OrganizationSettings>(`${base}/settings`);
    setSettings(current);
    if (
      view === "members" &&
      current.permissions.includes("platform.membership.read")
    ) {
      setMembers(
        await api<Page<Member>>(`${base}/memberships?offset=${page * 25}`),
      );
      setInvitations(
        await api<Page<Invitation>>(
          `${base}/invitations?offset=${invitePage * 25}`,
        ),
      );
    }
    if (view === "audit" && current.permissions.includes("platform.audit.read"))
      setEvents(
        await api<Page<Event>>(`${base}/audit-events?offset=${page * 25}`),
      );
  }, [base, view, page, invitePage]);
  useEffect(() => {
    let active = true;
    Promise.resolve()
      .then(load)
      .catch((e) => {
        if (active) {
          setSettings(null);
          setFailed(true);
          setMessage(e.message);
        }
      });
    return () => {
      active = false;
    };
  }, [load]);
  async function run(action: () => Promise<unknown>, success: string) {
    setBusy(true);
    setMessage("");
    setFailed(false);
    try {
      await action();
      await load();
      setMessage(success);
    } catch (e) {
      setFailed(true);
      setMessage(e instanceof Error ? e.message : "Request failed");
    } finally {
      setBusy(false);
    }
  }
  async function save(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!settings) return;
    const form = new FormData(event.currentTarget);
    await run(
      () =>
        mutate(
          `${base}/settings`,
          {
            display_name: form.get("display_name"),
            timezone: form.get("timezone"),
            locale: form.get("locale"),
          },
          "PATCH",
          { "If-Match": `"${settings.version}"` },
        ),
      "Settings saved.",
    );
  }
  async function invite(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    inviteKey.current ||= crypto.randomUUID();
    await run(async () => {
      await mutate(
        `${base}/invitations`,
        { email: form.get("email"), role: form.get("role") },
        "POST",
        { "Idempotency-Key": inviteKey.current },
      );
      inviteKey.current = "";
    }, "Invitation queued for email delivery.");
  }
  function selectTransfer(member: Member) {
    setTransferTarget(member);
    transferDialog.current?.showModal();
  }
  async function transfer(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!transferTarget) return;
    const member = transferTarget;
    const form = event.currentTarget;
    const password = new FormData(form).get("password");
    await run(async () => {
      await mutate("auth/reauthentication", { password });
      transferKeys.current[member.id] ||= crypto.randomUUID();
      await mutate(
        `${base}/ownership-transfers`,
        { membership_id: member.id },
        "POST",
        { "Idempotency-Key": transferKeys.current[member.id] },
      );
    }, "Ownership transferred.");
    form.reset();
    transferDialog.current?.close();
  }
  const allowed = (permission: string) =>
    settings?.permissions.includes(permission);
  return (
    <Shell email={session.email}>
      <dialog
        ref={transferDialog}
        className="card transfer-dialog"
        aria-labelledby="transfer-title"
      >
        <form onSubmit={transfer}>
          <h2 id="transfer-title">Transfer ownership</h2>
          <p>
            Make {transferTarget?.email} the owner? You will become an admin.
          </p>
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
          <div className="actions">
            <button type="submit" disabled={busy}>
              Transfer ownership
            </button>
            <button
              type="button"
              className="quiet"
              disabled={busy}
              onClick={() => transferDialog.current?.close()}
            >
              Cancel
            </button>
          </div>
        </form>
      </dialog>
      <section className="page-heading">
        <Link className="back" href="/organizations">
          ← All organizations
        </Link>
        <h1>{settings?.display_name || "Organization"}</h1>
        {settings && <span className="badge">{settings.role}</span>}
      </section>
      <Notice message={message} error={failed} />
      {settings ? (
        <>
          <nav className="tabs" aria-label="Organization">
            <Link href={`/organizations/${id}/workspace`}>Workspace</Link>
            <Link
              aria-current={view === "settings" ? "page" : undefined}
              href={`/organizations/${id}/settings`}
            >
              Settings
            </Link>
            {allowed("platform.module.read") && (
              <Link href={`/organizations/${id}/modules`}>Modules</Link>
            )}
            {allowed("knowledge.read") && (
              <Link href={`/organizations/${id}/documents`}>Documents</Link>
            )}
            {allowed("events.read") && (
              <>
                <Link href={`/organizations/${id}/commercial-activity`}>
                  Commercial activity
                </Link>
                <Link href={`/organizations/${id}/analyst`}>
                  Business Analyst
                </Link>
              </>
            )}
            {allowed("platform.membership.read") && (
              <Link
                aria-current={view === "members" ? "page" : undefined}
                href={`/organizations/${id}/members`}
              >
                People & invitations
              </Link>
            )}
            {allowed("platform.audit.read") && (
              <Link
                aria-current={view === "audit" ? "page" : undefined}
                href={`/organizations/${id}/audit`}
              >
                Audit history
              </Link>
            )}
          </nav>
          {view === "settings" && (
            <div className="settings-grid">
              <form className="card" key={settings.version} onSubmit={save}>
                <p className="eyebrow">ORGANIZATION DETAILS</p>
                <h2>General settings</h2>
                <label>
                  Organization name
                  <input
                    name="display_name"
                    defaultValue={settings.display_name}
                    disabled={!allowed("platform.organization.update")}
                    required
                    maxLength={120}
                  />
                </label>
                <label>
                  Timezone
                  <input
                    name="timezone"
                    defaultValue={settings.timezone}
                    disabled={!allowed("platform.organization.update")}
                    required
                    maxLength={100}
                  />
                </label>
                <label>
                  Locale
                  <input
                    name="locale"
                    defaultValue={settings.locale}
                    disabled={!allowed("platform.organization.update")}
                    required
                    maxLength={30}
                  />
                </label>
                {allowed("platform.organization.update") ? (
                  <button disabled={busy}>Save settings</button>
                ) : (
                  <p>Your membership allows viewing these settings.</p>
                )}
              </form>
              <aside className="card muted-card">
                <h2>Your access</h2>
                <p>
                  You are an <strong>{settings.role}</strong> in this
                  organization.
                </p>
                <p>
                  Access is checked each time you open or change organization
                  data.
                </p>
                {settings.role !== "owner" && (
                  <button
                    className="danger"
                    disabled={busy}
                    onClick={() => {
                      if (
                        window.confirm(
                          "Leave this organization? An administrator must resolve any future rejoin request.",
                        )
                      )
                        void run(async () => {
                          await mutate(`${base}/membership-departures`);
                          navigateFresh("/organizations");
                        }, "Membership ended.");
                    }}
                  >
                    Leave organization
                  </button>
                )}
                {settings.role === "owner" && (
                  <p>
                    To leave, first transfer ownership to another active member
                    from the people page.
                  </p>
                )}
              </aside>
            </div>
          )}
          {view === "members" &&
            (allowed("platform.membership.read") ? (
              <>
                <div className="card">
                  <div className="toolbar">
                    <h2>People</h2>
                    <button
                      className="quiet"
                      disabled={busy}
                      onClick={() => void run(load, "People refreshed.")}
                    >
                      Refresh people
                    </button>
                  </div>
                  <div className="table-scroll">
                    <table>
                      <thead>
                        <tr>
                          <th>Email</th>
                          <th>Role</th>
                          <th>Status</th>
                          <th>Actions</th>
                        </tr>
                      </thead>
                      <tbody>
                        {members?.items.map((m) => (
                          <tr key={m.id}>
                            <td>{m.email}</td>
                            <td>{m.role}</td>
                            <td>{m.status}</td>
                            <td>
                              <div className="actions">
                                {m.status === "active" &&
                                  m.role !== "owner" &&
                                  m.email !== session.email && (
                                    <>
                                      {settings.role === "owner" && (
                                        <button
                                          className="quiet"
                                          disabled={busy}
                                          onClick={() =>
                                            void run(
                                              () =>
                                                mutate(
                                                  `${base}/memberships/${m.id}`,
                                                  {
                                                    role:
                                                      m.role === "admin"
                                                        ? "member"
                                                        : "admin",
                                                  },
                                                  "PATCH",
                                                ),
                                              "Role updated.",
                                            )
                                          }
                                        >
                                          Make{" "}
                                          {m.role === "admin"
                                            ? "member"
                                            : "admin"}
                                        </button>
                                      )}
                                      {(settings.role === "owner" ||
                                        m.role === "member") && (
                                        <button
                                          className="quiet danger"
                                          disabled={busy}
                                          onClick={() => {
                                            if (
                                              window.confirm(
                                                `Remove ${m.email}?`,
                                              )
                                            )
                                              void run(
                                                () =>
                                                  mutate(
                                                    `${base}/memberships/${m.id}`,
                                                    undefined,
                                                    "DELETE",
                                                  ),
                                                "Membership removed.",
                                              );
                                          }}
                                        >
                                          Remove
                                        </button>
                                      )}
                                      {settings.role === "owner" && (
                                        <button
                                          className="quiet"
                                          disabled={busy}
                                          onClick={() => selectTransfer(m)}
                                        >
                                          Transfer ownership
                                        </button>
                                      )}
                                    </>
                                  )}
                              </div>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  {members && (
                    <Pager
                      page={page}
                      total={members.total}
                      setPage={setPage}
                    />
                  )}
                </div>
                <div className="settings-grid">
                  <form className="card" onSubmit={invite}>
                    <h2>Invite someone</h2>
                    <label>
                      Email address
                      <input
                        name="email"
                        type="email"
                        required
                        maxLength={320}
                        onChange={() => {
                          inviteKey.current = "";
                        }}
                      />
                    </label>
                    <label>
                      Role
                      <select
                        name="role"
                        onChange={() => {
                          inviteKey.current = "";
                        }}
                      >
                        <option value="member">Member</option>
                        {settings.role === "owner" && (
                          <option value="admin">Admin</option>
                        )}
                      </select>
                    </label>
                    <button disabled={busy}>Send invitation</button>
                    <p className="helper">
                      Invitations expire after 72 hours. The recipient needs a
                      verified account with this email.
                    </p>
                    {!session.email_delivery_configured && (
                      <p className="notice">
                        Live email is disabled; invitations remain queued for
                        controlled SMTP tests.
                      </p>
                    )}
                  </form>
                  <section className="card">
                    <h2>Invitations</h2>
                    {invitations?.items.length === 0 && (
                      <p>No invitations yet.</p>
                    )}
                    <ul>
                      {invitations?.items.map((i) => (
                        <li key={i.id}>
                          <span>
                            {i.email}
                            <small className="block">
                              {i.role} ·{" "}
                              {i.accepted_at
                                ? "Accepted"
                                : i.revoked_at
                                  ? "Revoked"
                                  : new Date(i.expires_at) < new Date()
                                    ? "Expired"
                                    : "Pending"}
                            </small>
                          </span>
                          {!i.accepted_at &&
                            !i.revoked_at &&
                            (settings.role === "owner" ||
                              i.role === "member") && (
                              <button
                                className="quiet"
                                disabled={busy}
                                onClick={() =>
                                  void run(
                                    () =>
                                      mutate(
                                        `${base}/invitations/${i.id}`,
                                        undefined,
                                        "DELETE",
                                      ),
                                    "Invitation revoked.",
                                  )
                                }
                              >
                                Revoke
                              </button>
                            )}
                        </li>
                      ))}
                    </ul>
                    {invitations && (
                      <Pager
                        page={invitePage}
                        total={invitations.total}
                        setPage={setInvitePage}
                      />
                    )}
                  </section>
                </div>
              </>
            ) : (
              <p>You do not have permission to view the member list.</p>
            ))}
          {view === "audit" &&
            (allowed("platform.audit.read") ? (
              <section className="card">
                <h2>Audit history</h2>
                <p>Organization actions and their recorded outcomes.</p>
                <div className="table-scroll">
                  <table>
                    <thead>
                      <tr>
                        <th>When</th>
                        <th>Action</th>
                        <th>Outcome</th>
                        <th>Request</th>
                      </tr>
                    </thead>
                    <tbody>
                      {events?.items.map((e) => (
                        <tr key={e.id}>
                          <td>{new Date(e.created_at).toLocaleString()}</td>
                          <td>{e.action}</td>
                          <td>{e.outcome}</td>
                          <td>
                            <code>{e.request_id}</code>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                {events && (
                  <Pager page={page} total={events.total} setPage={setPage} />
                )}
              </section>
            ) : (
              <p>You do not have permission to view audit history.</p>
            ))}
        </>
      ) : (
        !failed && <p role="status">Loading organization…</p>
      )}
    </Shell>
  );
}
function Pager({
  page,
  total,
  setPage,
}: {
  page: number;
  total: number;
  setPage: (page: number) => void;
}) {
  return (
    <div className="pager">
      <button
        className="quiet"
        disabled={page === 0}
        onClick={() => setPage(page - 1)}
      >
        Previous
      </button>
      <span>
        {total ? page * 25 + 1 : 0}–{Math.min((page + 1) * 25, total)} of{" "}
        {total}
      </span>
      <button
        className="quiet"
        disabled={(page + 1) * 25 >= total}
        onClick={() => setPage(page + 1)}
      >
        Next
      </button>
    </div>
  );
}
