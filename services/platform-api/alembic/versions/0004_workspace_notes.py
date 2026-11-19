"""Reviewed Workspace Notes schema; tenant requests perform DML only."""

from alembic import op

revision = "0004_workspace_notes"
down_revision = "0003_module_engine"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
CREATE SCHEMA workspace_notes;
REVOKE ALL ON SCHEMA workspace_notes FROM PUBLIC;
GRANT USAGE ON SCHEMA workspace_notes TO busiimu_runtime;
CREATE TABLE workspace_notes.workspaces (
 id uuid PRIMARY KEY, tenant_id uuid NOT NULL UNIQUE,
 installation_id uuid NOT NULL, created_by uuid NOT NULL,
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(), UNIQUE(tenant_id,id),
 FOREIGN KEY(tenant_id,installation_id) REFERENCES module_engine.installations(tenant_id,id)
);
CREATE TABLE workspace_notes.notes (
 id uuid PRIMARY KEY, tenant_id uuid NOT NULL, workspace_id uuid NOT NULL,
 title text NOT NULL CHECK(length(title) BETWEEN 1 AND 120),
 body text NOT NULL CHECK(length(body)<=2000), created_by uuid NOT NULL,
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 FOREIGN KEY(tenant_id,workspace_id) REFERENCES workspace_notes.workspaces(tenant_id,id)
);
CREATE INDEX ON workspace_notes.notes(tenant_id,created_at,id);
INSERT INTO platform.module_schema_revisions VALUES ('0004_workspace_notes');
""")
    for table in ("workspaces", "notes"):
        op.execute(f"""
ALTER TABLE workspace_notes.{table} ENABLE ROW LEVEL SECURITY;
ALTER TABLE workspace_notes.{table} FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_scope ON workspace_notes.{table} TO busiimu_runtime
 USING (tenant_id=NULLIF(current_setting('app.tenant_id',true),'')::uuid
 AND NULLIF(current_setting('app.actor_id',true),'') IS NOT NULL)
 WITH CHECK (tenant_id=NULLIF(current_setting('app.tenant_id',true),'')::uuid
 AND NULLIF(current_setting('app.actor_id',true),'') IS NOT NULL);
GRANT SELECT,INSERT ON workspace_notes.{table} TO busiimu_runtime;
""")


def downgrade() -> None:
    op.execute("""
DROP SCHEMA workspace_notes CASCADE;
DELETE FROM platform.module_schema_revisions WHERE revision='0004_workspace_notes';
""")
