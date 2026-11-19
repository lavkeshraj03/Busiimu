"""Durable tenant module installation and operation history."""

from alembic import op

revision = "0003_module_engine"
down_revision = "0002_platform"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
CREATE TABLE platform.module_schema_revisions (revision text PRIMARY KEY);
GRANT SELECT ON platform.module_schema_revisions TO busiimu_runtime;
CREATE SCHEMA module_engine;
REVOKE ALL ON SCHEMA module_engine FROM PUBLIC;
GRANT USAGE ON SCHEMA module_engine TO busiimu_runtime;
CREATE TABLE module_engine.operations (
 id uuid PRIMARY KEY, tenant_id uuid NOT NULL REFERENCES tenancy.organizations(id),
 actor_id uuid NOT NULL, session_id uuid NOT NULL,
 action text NOT NULL CHECK(action IN ('install','configure','recover')),
 target text NOT NULL, key text NOT NULL CHECK(length(key) BETWEEN 1 AND 128),
 payload_hash text NOT NULL, plan_hash text NOT NULL, release_fingerprint text NOT NULL,
 plan jsonb NOT NULL, status text NOT NULL CHECK(status IN
 ('PENDING','SUCCEEDED','FAILED','CANCELLED')),
 revision integer NOT NULL DEFAULT 1 CHECK(revision>0),
 deadline timestamptz NOT NULL DEFAULT (clock_timestamp()+interval '30 seconds'),
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(), completed_at timestamptz,
 failure_code text CHECK(failure_code IN ('apply_failed','apply_timeout','deployment_changed')),
 http_status integer, result jsonb, parent_id uuid, recovered_by uuid,
 UNIQUE(tenant_id,id), UNIQUE(tenant_id,actor_id,action,key),
 FOREIGN KEY(tenant_id,parent_id) REFERENCES module_engine.operations(tenant_id,id),
 FOREIGN KEY(tenant_id,recovered_by) REFERENCES module_engine.operations(tenant_id,id)
 DEFERRABLE INITIALLY DEFERRED
);
CREATE UNIQUE INDEX one_pending_module_operation ON module_engine.operations(tenant_id)
 WHERE status='PENDING';
CREATE INDEX ON module_engine.operations(tenant_id,created_at,id);
CREATE TABLE module_engine.installations (
 id uuid PRIMARY KEY, tenant_id uuid NOT NULL REFERENCES tenancy.organizations(id),
 module_name text NOT NULL, version text, manifest_digest text, package_digest text,
 state text NOT NULL CHECK(state IN
 ('INSTALLING','CONFIGURING','INSTALLED','ACTIVE','SUSPENDED','FAILED','UNINSTALLED')),
 configuration_version integer NOT NULL DEFAULT 0 CHECK(configuration_version>=0),
 configuration jsonb NOT NULL DEFAULT '{}', revision integer NOT NULL CHECK(revision>0),
 current_operation uuid, created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 UNIQUE(tenant_id,id), UNIQUE(tenant_id,module_name),
 FOREIGN KEY(tenant_id,current_operation) REFERENCES module_engine.operations(tenant_id,id),
 CHECK(state NOT IN ('INSTALLED','ACTIVE','SUSPENDED') OR
 (version IS NOT NULL AND manifest_digest IS NOT NULL AND package_digest IS NOT NULL
 AND configuration_version>0))
);
CREATE TABLE module_engine.operation_items (
 tenant_id uuid NOT NULL, operation_id uuid NOT NULL, installation_id uuid NOT NULL,
 position integer NOT NULL CHECK(position>=0), desired jsonb NOT NULL,
 prior jsonb, intent_revision integer NOT NULL,
 PRIMARY KEY(tenant_id,operation_id,installation_id), UNIQUE(tenant_id,operation_id,position),
 FOREIGN KEY(tenant_id,operation_id) REFERENCES module_engine.operations(tenant_id,id),
 FOREIGN KEY(tenant_id,installation_id) REFERENCES module_engine.installations(tenant_id,id)
);
CREATE TABLE module_engine.dependency_locks (
 tenant_id uuid NOT NULL, installation_id uuid NOT NULL, dependency_id uuid NOT NULL,
 version text NOT NULL, package_digest text NOT NULL,
 kind text NOT NULL CHECK(kind IN ('required','optional')),
 PRIMARY KEY(tenant_id,installation_id,dependency_id), CHECK(installation_id<>dependency_id),
 FOREIGN KEY(tenant_id,installation_id) REFERENCES module_engine.installations(tenant_id,id),
 FOREIGN KEY(tenant_id,dependency_id) REFERENCES module_engine.installations(tenant_id,id)
);
CREATE TABLE module_engine.applied_steps (
 tenant_id uuid NOT NULL, installation_id uuid NOT NULL, step_id text NOT NULL,
 version text NOT NULL, checksum text NOT NULL,
 applied_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY(tenant_id,installation_id,step_id),
 FOREIGN KEY(tenant_id,installation_id) REFERENCES module_engine.installations(tenant_id,id)
);
INSERT INTO platform.module_schema_revisions VALUES ('0003_module_engine');
""")
    for table in (
        "operations",
        "installations",
        "operation_items",
        "dependency_locks",
        "applied_steps",
    ):
        op.execute(f"""
ALTER TABLE module_engine.{table} ENABLE ROW LEVEL SECURITY;
ALTER TABLE module_engine.{table} FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_scope ON module_engine.{table} TO busiimu_runtime
 USING (tenant_id=NULLIF(current_setting('app.tenant_id',true),'')::uuid
 AND NULLIF(current_setting('app.actor_id',true),'') IS NOT NULL)
 WITH CHECK (tenant_id=NULLIF(current_setting('app.tenant_id',true),'')::uuid
 AND NULLIF(current_setting('app.actor_id',true),'') IS NOT NULL);
GRANT SELECT,INSERT ON module_engine.{table} TO busiimu_runtime;
""")
    op.execute("""
GRANT UPDATE ON module_engine.operations,module_engine.installations TO busiimu_runtime;
GRANT DELETE ON module_engine.dependency_locks TO busiimu_runtime;
""")


def downgrade() -> None:
    op.execute("DROP SCHEMA module_engine CASCADE; DROP TABLE platform.module_schema_revisions;")
