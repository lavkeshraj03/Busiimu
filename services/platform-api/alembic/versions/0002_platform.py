"""Identity, tenant isolation, audit and encrypted delivery outbox."""

from alembic import op

revision = "0002_platform"
down_revision = "0001_foundation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(r"""
DO $$ BEGIN
 IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='busiimu_identity_runtime') THEN
  CREATE ROLE busiimu_identity_runtime NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
NOBYPASSRLS;
 END IF;
 IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='busiimu_mail_runtime') THEN
  CREATE ROLE busiimu_mail_runtime NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
 END IF;
 IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='busiimu_tenant_bootstrap') THEN
  CREATE ROLE busiimu_tenant_bootstrap NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
NOBYPASSRLS;
 END IF;
 IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='busiimu_proof_reader') THEN
  CREATE ROLE busiimu_proof_reader NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
 END IF;
END $$;
CREATE SCHEMA identity;
CREATE SCHEMA tenancy;
CREATE SCHEMA audit;
CREATE SCHEMA notifications;
REVOKE ALL ON SCHEMA identity,tenancy,audit,notifications FROM PUBLIC;
CREATE TABLE identity.users (
 id uuid PRIMARY KEY, canonical_email text NOT NULL UNIQUE, email text NOT NULL,
 password_hash text NOT NULL, status text NOT NULL DEFAULT 'pending_verification'
 CHECK(status IN ('pending_verification','active','disabled')), created_at timestamptz NOT
NULL DEFAULT now()
);
CREATE TABLE identity.sessions (
 id uuid PRIMARY KEY, user_id uuid NOT NULL REFERENCES identity.users(id),
 digest text NOT NULL UNIQUE, csrf text NOT NULL, issued_at timestamptz NOT NULL DEFAULT
now(),
 last_seen_at timestamptz NOT NULL DEFAULT now(), expires_at timestamptz NOT NULL,
 revoked_at timestamptz, reauthenticated_at timestamptz
);
CREATE INDEX ON identity.sessions(user_id);
CREATE TABLE identity.challenge_tokens (
 id uuid PRIMARY KEY, user_id uuid NOT NULL REFERENCES identity.users(id), digest text NOT
NULL UNIQUE,
 purpose text NOT NULL CHECK(purpose IN ('verification','reset')),
 expires_at timestamptz NOT NULL, consumed_at timestamptz, created_at timestamptz NOT NULL
DEFAULT now()
);
CREATE INDEX ON identity.challenge_tokens(user_id,purpose);
CREATE TABLE tenancy.organizations (
 id uuid PRIMARY KEY, display_name text NOT NULL CHECK(length(display_name) BETWEEN 1 AND
120),
 status text NOT NULL DEFAULT 'active' CHECK(status IN ('active','suspended')),
 created_by uuid NOT NULL REFERENCES identity.users(id), request_key text NOT NULL,
 request_hash text NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
 UNIQUE(created_by,request_key)
);
CREATE TABLE tenancy.organization_settings (
 tenant_id uuid PRIMARY KEY REFERENCES tenancy.organizations(id),
 timezone text NOT NULL DEFAULT 'UTC', locale text NOT NULL DEFAULT 'en',
 version integer NOT NULL DEFAULT 1 CHECK(version>0)
);
CREATE TABLE tenancy.memberships (
 id uuid PRIMARY KEY, tenant_id uuid NOT NULL REFERENCES tenancy.organizations(id),
 user_id uuid NOT NULL REFERENCES identity.users(id),
 role text NOT NULL CHECK(role IN ('owner','admin','member')),
 status text NOT NULL DEFAULT 'active' CHECK(status IN ('active','removed')),
 created_at timestamptz NOT NULL DEFAULT now(), UNIQUE(tenant_id,user_id),
UNIQUE(tenant_id,id)
);
CREATE INDEX ON tenancy.memberships(user_id);
CREATE TABLE tenancy.invitations (
 id uuid PRIMARY KEY, tenant_id uuid NOT NULL REFERENCES tenancy.organizations(id),
 email text NOT NULL, canonical_email text NOT NULL,
 role text NOT NULL CHECK(role IN ('admin','member')), issuer_id uuid NOT NULL,
 digest text NOT NULL UNIQUE, expires_at timestamptz NOT NULL,
 revoked_at timestamptz, accepted_at timestamptz, created_at timestamptz NOT NULL DEFAULT
now(),
 FOREIGN KEY(tenant_id,issuer_id) REFERENCES tenancy.memberships(tenant_id,id)
);
CREATE INDEX ON tenancy.invitations(tenant_id,canonical_email);
CREATE TABLE tenancy.command_receipts (
 tenant_id uuid NOT NULL REFERENCES tenancy.organizations(id), actor_id uuid NOT NULL,
 operation text NOT NULL, key text NOT NULL, request_hash text NOT NULL, result jsonb NOT
NULL,
 PRIMARY KEY(tenant_id,actor_id,operation,key)
);
CREATE TABLE audit.events (
 id uuid PRIMARY KEY, tenant_id uuid REFERENCES tenancy.organizations(id), actor_id uuid,
 session_id uuid, request_id text NOT NULL, action text NOT NULL, resource_id text,
 outcome text NOT NULL CHECK(outcome IN ('success','denied')), created_at timestamptz NOT NULL
DEFAULT now()
);
CREATE INDEX ON audit.events(tenant_id,created_at,id);
CREATE TABLE notifications.delivery_outbox (
 id uuid PRIMARY KEY, tenant_id uuid REFERENCES tenancy.organizations(id),
 proof_kind text NOT NULL CHECK(proof_kind IN ('verification','reset','invitation')), proof_id
uuid NOT NULL,
 payload text, expires_at timestamptz NOT NULL, state text NOT NULL DEFAULT 'pending'
 CHECK(state IN ('pending','sending','sent','expired','failed')),
 attempts integer NOT NULL DEFAULT 0, available_at timestamptz NOT NULL DEFAULT now(),
 lease_until timestamptz, lease_id uuid, last_error text, created_at timestamptz NOT NULL
DEFAULT now()
);
CREATE INDEX ON notifications.delivery_outbox(state,available_at);
GRANT USAGE ON SCHEMA identity TO busiimu_identity_runtime,busiimu_proof_reader;
GRANT SELECT,INSERT,UPDATE ON identity.users,identity.sessions,identity.challenge_tokens TO
busiimu_identity_runtime;
GRANT SELECT(id,status) ON identity.users TO busiimu_proof_reader;
GRANT SELECT(id,user_id,purpose,expires_at,consumed_at) ON identity.challenge_tokens TO
busiimu_proof_reader;
GRANT USAGE ON SCHEMA tenancy TO busiimu_runtime,busiimu_tenant_bootstrap;
GRANT SELECT,UPDATE ON tenancy.organizations,tenancy.organization_settings TO busiimu_runtime;
GRANT SELECT,INSERT,UPDATE ON tenancy.memberships,tenancy.invitations TO busiimu_runtime;
GRANT SELECT,INSERT ON tenancy.command_receipts TO busiimu_runtime;
GRANT SELECT,INSERT ON tenancy.organizations,tenancy.organization_settings,tenancy.memberships
TO busiimu_tenant_bootstrap;
GRANT SELECT ON tenancy.invitations TO busiimu_tenant_bootstrap;
GRANT USAGE ON SCHEMA audit TO busiimu_runtime,busiimu_identity_runtime;
GRANT INSERT ON audit.events TO busiimu_runtime,busiimu_identity_runtime;
GRANT SELECT ON audit.events TO busiimu_runtime;
GRANT USAGE ON SCHEMA notifications TO
busiimu_runtime,busiimu_identity_runtime,busiimu_mail_runtime;
GRANT INSERT ON notifications.delivery_outbox TO busiimu_runtime,busiimu_identity_runtime;
GRANT SELECT,UPDATE ON notifications.delivery_outbox TO busiimu_mail_runtime;
""")
    for table in (
        "organizations",
        "organization_settings",
        "memberships",
        "invitations",
        "command_receipts",
    ):
        column = "id" if table == "organizations" else "tenant_id"
        op.execute(f"""
ALTER TABLE tenancy.{table} ENABLE ROW LEVEL SECURITY;
ALTER TABLE tenancy.{table} FORCE ROW LEVEL SECURITY;
CREATE POLICY scoped ON tenancy.{table} TO busiimu_runtime
 USING ({column}=nullif(current_setting('app.tenant_id',true),'')::uuid
 AND nullif(current_setting('app.actor_id',true),'') IS NOT NULL)
 WITH CHECK ({column}=nullif(current_setting('app.tenant_id',true),'')::uuid
 AND nullif(current_setting('app.actor_id',true),'') IS NOT NULL);
CREATE POLICY bootstrap_read ON tenancy.{table} FOR SELECT TO busiimu_tenant_bootstrap USING (true);
""")
        if table not in {"invitations", "command_receipts"}:
            op.execute(
                f"CREATE POLICY bootstrap_insert ON tenancy.{table} FOR INSERT "
                "TO busiimu_tenant_bootstrap WITH CHECK (true)"
            )
    op.execute(r"""
ALTER TABLE audit.events ENABLE ROW LEVEL SECURITY;
ALTER TABLE audit.events FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_audit ON audit.events TO busiimu_runtime
 USING (tenant_id=nullif(current_setting('app.tenant_id',true),'')::uuid
 AND nullif(current_setting('app.actor_id',true),'') IS NOT NULL)
 WITH CHECK (tenant_id=nullif(current_setting('app.tenant_id',true),'')::uuid
 AND actor_id=nullif(current_setting('app.actor_id',true),'')::uuid);
CREATE POLICY global_audit ON audit.events FOR INSERT TO busiimu_identity_runtime WITH CHECK
(tenant_id IS NULL);
ALTER TABLE notifications.delivery_outbox ENABLE ROW LEVEL SECURITY;
ALTER TABLE notifications.delivery_outbox FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_mail ON notifications.delivery_outbox FOR INSERT TO busiimu_runtime
 WITH CHECK (tenant_id=nullif(current_setting('app.tenant_id',true),'')::uuid
 AND nullif(current_setting('app.actor_id',true),'') IS NOT NULL);
CREATE POLICY identity_mail ON notifications.delivery_outbox FOR INSERT TO
busiimu_identity_runtime WITH CHECK (tenant_id IS NULL);
CREATE POLICY deliver_mail ON notifications.delivery_outbox TO busiimu_mail_runtime USING
(true) WITH CHECK (true);
CREATE FUNCTION tenancy.list_my_organizations(p_actor uuid)
 RETURNS TABLE(id uuid,display_name text,role text,membership_id uuid)
 LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
 SELECT o.id,o.display_name,m.role,m.id FROM tenancy.organizations o
 JOIN tenancy.memberships m ON m.tenant_id=o.id
 WHERE p_actor=nullif(current_setting('app.actor_id',true),'')::uuid
 AND m.user_id=p_actor AND m.status='active' AND o.status='active'
 $$;
ALTER FUNCTION tenancy.list_my_organizations(uuid) OWNER TO busiimu_tenant_bootstrap;
REVOKE ALL ON FUNCTION tenancy.list_my_organizations(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION tenancy.list_my_organizations(uuid) TO busiimu_runtime;
CREATE FUNCTION tenancy.create_organization_with_owner(p_actor uuid,p_id uuid,p_member
uuid,p_name text,p_key text,p_hash text)
 RETURNS TABLE(id uuid,created boolean)
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
 DECLARE existing tenancy.organizations%ROWTYPE;
 BEGIN
 IF p_actor IS DISTINCT FROM nullif(current_setting('app.actor_id',true),'')::uuid THEN
  RAISE EXCEPTION 'invalid actor' USING ERRCODE='42501'; END IF;
 PERFORM pg_advisory_xact_lock(hashtextextended(p_actor::text,0));
 SELECT * INTO existing FROM tenancy.organizations o WHERE o.created_by=p_actor AND
o.request_key=p_key;
 IF FOUND THEN
  IF existing.request_hash<>p_hash THEN RAISE EXCEPTION 'idempotency conflict' USING
ERRCODE='23505'; END IF;
  RETURN QUERY SELECT existing.id,false; RETURN;
 END IF;
 INSERT INTO tenancy.organizations(id,display_name,created_by,request_key,request_hash)
VALUES(p_id,p_name,p_actor,p_key,p_hash);
 INSERT INTO tenancy.organization_settings(tenant_id) VALUES(p_id);
 INSERT INTO tenancy.memberships(id,tenant_id,user_id,role)
VALUES(p_member,p_id,p_actor,'owner');
 RETURN QUERY SELECT p_id,true;
 END $$;
ALTER FUNCTION tenancy.create_organization_with_owner(uuid,uuid,uuid,text,text,text) OWNER TO
busiimu_tenant_bootstrap;
REVOKE ALL ON FUNCTION tenancy.create_organization_with_owner(uuid,uuid,uuid,text,text,text)
FROM PUBLIC;
GRANT EXECUTE ON FUNCTION
tenancy.create_organization_with_owner(uuid,uuid,uuid,text,text,text) TO busiimu_runtime;
CREATE FUNCTION tenancy.lookup_invitation(p_actor uuid,p_email text,p_digest text)
 RETURNS TABLE(id uuid,tenant_id uuid)
 LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
 SELECT i.id,i.tenant_id FROM tenancy.invitations i JOIN tenancy.organizations o ON
o.id=i.tenant_id
 WHERE p_actor=nullif(current_setting('app.actor_id',true),'')::uuid AND
i.canonical_email=p_email
 AND i.digest=p_digest AND i.expires_at>now() AND i.revoked_at IS NULL AND i.accepted_at IS
NULL AND o.status='active'
 $$;
ALTER FUNCTION tenancy.lookup_invitation(uuid,text,text) OWNER TO busiimu_tenant_bootstrap;
REVOKE ALL ON FUNCTION tenancy.lookup_invitation(uuid,text,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION tenancy.lookup_invitation(uuid,text,text) TO busiimu_runtime;
CREATE FUNCTION identity.delivery_proof_valid(p_id uuid) RETURNS boolean LANGUAGE sql STABLE
 SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
 SELECT EXISTS(SELECT FROM identity.challenge_tokens t JOIN identity.users u ON u.id=t.user_id
 WHERE t.id=p_id AND t.consumed_at IS NULL AND t.expires_at>now() AND u.status<>'disabled')
$$;
ALTER FUNCTION identity.delivery_proof_valid(uuid) OWNER TO busiimu_proof_reader;
REVOKE ALL ON FUNCTION identity.delivery_proof_valid(uuid) FROM PUBLIC;
GRANT USAGE ON SCHEMA identity TO busiimu_mail_runtime;
GRANT EXECUTE ON FUNCTION identity.delivery_proof_valid(uuid) TO busiimu_mail_runtime;
CREATE FUNCTION tenancy.delivery_proof_valid(p_id uuid) RETURNS boolean LANGUAGE sql STABLE
 SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
 SELECT EXISTS(SELECT FROM tenancy.invitations i JOIN tenancy.organizations o ON
o.id=i.tenant_id
 JOIN tenancy.memberships m ON m.id=i.issuer_id AND m.tenant_id=i.tenant_id
 WHERE i.id=p_id AND i.revoked_at IS NULL AND i.accepted_at IS NULL AND i.expires_at>now()
 AND o.status='active' AND m.status='active' AND (m.role='owner' OR (m.role='admin' AND
i.role='member'))) $$;
ALTER FUNCTION tenancy.delivery_proof_valid(uuid) OWNER TO busiimu_tenant_bootstrap;
REVOKE ALL ON FUNCTION tenancy.delivery_proof_valid(uuid) FROM PUBLIC;
GRANT USAGE ON SCHEMA tenancy TO busiimu_mail_runtime;
GRANT EXECUTE ON FUNCTION tenancy.delivery_proof_valid(uuid) TO busiimu_mail_runtime;
""")


def downgrade() -> None:
    # Only for disposable test databases. Customer-data rollback uses forward repair.
    op.execute(
        """
DROP SCHEMA notifications CASCADE; DROP SCHEMA audit CASCADE; DROP SCHEMA tenancy
CASCADE; DROP SCHEMA identity CASCADE
"""
    )
