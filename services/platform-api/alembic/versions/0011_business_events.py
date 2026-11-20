"""Transactional domain outbox and a dedicated consumer activity projection."""

from alembic import op

revision = "0011_business_events"
down_revision = "0010_commercial_workflow"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
DO $$ BEGIN
 IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='busiimu_event_runtime') THEN
  CREATE ROLE busiimu_event_runtime NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
   NOREPLICATION NOBYPASSRLS;
 END IF;
END $$;
CREATE SCHEMA events;
REVOKE ALL ON SCHEMA events FROM PUBLIC;
GRANT USAGE ON SCHEMA events TO busiimu_runtime,busiimu_event_runtime;
CREATE TABLE events.outbox (
 id uuid PRIMARY KEY,
 tenant_id uuid NOT NULL REFERENCES tenancy.organizations(id),
 event_type text NOT NULL CHECK(event_type IN ('sales.order.shipped','accounting.invoice.posted')),
 schema_version smallint NOT NULL CHECK(schema_version=1),
 occurred_at timestamptz NOT NULL,
 correlation_id text NOT NULL CHECK(length(correlation_id) BETWEEN 1 AND 64),
 resource_id uuid NOT NULL,
 state text NOT NULL DEFAULT 'pending' CHECK(state IN ('pending','leased','published','dead')),
 attempts integer NOT NULL DEFAULT 0 CHECK(attempts>=0),
 available_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 lease_id uuid,
 lease_until timestamptz,
 last_error text CHECK(last_error IN ('broker_unavailable','attempt_limit')),
 published_at timestamptz,
 CHECK ((state='leased')=(lease_id IS NOT NULL AND lease_until IS NOT NULL)),
 UNIQUE(tenant_id,id),
 UNIQUE(tenant_id,event_type,resource_id)
);
CREATE INDEX ON events.outbox(available_at,id) WHERE state IN ('pending','leased');
CREATE INDEX ON events.outbox(tenant_id,occurred_at,id);
CREATE TABLE events.commercial_activity (
 id uuid PRIMARY KEY,
 tenant_id uuid NOT NULL,
 event_type text NOT NULL,
 resource_id uuid NOT NULL,
 occurred_at timestamptz NOT NULL,
 recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 FOREIGN KEY (tenant_id,id) REFERENCES events.outbox(tenant_id,id)
);
CREATE INDEX ON events.commercial_activity(tenant_id,occurred_at,id);
""")
    for table in ("outbox", "commercial_activity"):
        op.execute(f"""
ALTER TABLE events.{table} ENABLE ROW LEVEL SECURITY;
ALTER TABLE events.{table} FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_events ON events.{table} TO busiimu_runtime
 USING (tenant_id=NULLIF(current_setting('app.tenant_id',true),'')::uuid
 AND NULLIF(current_setting('app.actor_id',true),'') IS NOT NULL)
 WITH CHECK (tenant_id=NULLIF(current_setting('app.tenant_id',true),'')::uuid
 AND NULLIF(current_setting('app.actor_id',true),'') IS NOT NULL);
CREATE POLICY event_processor ON events.{table} TO busiimu_event_runtime
 USING (true) WITH CHECK (true);
GRANT SELECT ON events.{table} TO busiimu_runtime,busiimu_event_runtime;
""")
    op.execute("""
GRANT INSERT(id,tenant_id,event_type,schema_version,occurred_at,correlation_id,resource_id)
 ON events.outbox TO busiimu_runtime;
GRANT UPDATE(state,attempts,available_at,last_error) ON events.outbox TO busiimu_runtime;
GRANT UPDATE(state,attempts,available_at,lease_id,lease_until,last_error,published_at)
 ON events.outbox TO busiimu_event_runtime;
GRANT INSERT(id,tenant_id,event_type,resource_id,occurred_at)
 ON events.commercial_activity TO busiimu_event_runtime;
""")


def downgrade() -> None:
    op.execute("""
DO $$ BEGIN
 IF EXISTS(SELECT 1 FROM events.outbox) THEN
  RAISE EXCEPTION 'Retained business events require a forward repair';
 END IF;
END $$;
DROP TABLE events.commercial_activity, events.outbox;
DROP SCHEMA events;
""")
