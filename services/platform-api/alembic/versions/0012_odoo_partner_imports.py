"""Tenant-owned Odoo partner mappings and import history."""

from alembic import op

revision = "0012_odoo_partner_imports"
down_revision = "0011_business_events"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
CREATE SCHEMA integrations;
REVOKE ALL ON SCHEMA integrations FROM PUBLIC;
GRANT USAGE ON SCHEMA integrations TO busiimu_runtime;
CREATE TABLE integrations.odoo_partner_map (
 tenant_id uuid NOT NULL REFERENCES tenancy.organizations(id),
 source text NOT NULL CHECK(length(source)=64),
 external_id bigint NOT NULL CHECK(external_id>0),
 party_id uuid NOT NULL,
 PRIMARY KEY(tenant_id,source,external_id),
 FOREIGN KEY(tenant_id,party_id) REFERENCES contacts.parties(tenant_id,id)
);
CREATE TABLE integrations.odoo_partner_imports (
 id uuid PRIMARY KEY,
 tenant_id uuid NOT NULL REFERENCES tenancy.organizations(id),
 source text NOT NULL CHECK(length(source)=64),
 start_cursor bigint NOT NULL CHECK(start_cursor>=0),
 end_cursor bigint NOT NULL CHECK(end_cursor>=start_cursor),
 imported integer NOT NULL CHECK(imported>=0),
 skipped integer NOT NULL CHECK(skipped>=0 AND skipped+imported<=50),
 more boolean NOT NULL,
 created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX ON integrations.odoo_partner_imports(tenant_id,source,end_cursor);
CREATE INDEX ON integrations.odoo_partner_imports(tenant_id,created_at,id);
CREATE INDEX parties_email_lookup ON contacts.parties(tenant_id,lower(email))
 WHERE email IS NOT NULL;
""")
    for table in ("odoo_partner_map", "odoo_partner_imports"):
        op.execute(f"""
ALTER TABLE integrations.{table} ENABLE ROW LEVEL SECURITY;
ALTER TABLE integrations.{table} FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_integrations ON integrations.{table} TO busiimu_runtime
 USING (tenant_id=NULLIF(current_setting('app.tenant_id',true),'')::uuid
 AND NULLIF(current_setting('app.actor_id',true),'') IS NOT NULL)
 WITH CHECK (tenant_id=NULLIF(current_setting('app.tenant_id',true),'')::uuid
 AND NULLIF(current_setting('app.actor_id',true),'') IS NOT NULL);
GRANT SELECT,INSERT ON integrations.{table} TO busiimu_runtime;
""")


def downgrade() -> None:
    op.execute("""
DO $$ BEGIN
 IF EXISTS(SELECT 1 FROM integrations.odoo_partner_imports)
 OR EXISTS(SELECT 1 FROM integrations.odoo_partner_map) THEN
  RAISE EXCEPTION 'Retained integration data requires a forward repair';
 END IF;
END $$;
DROP TABLE integrations.odoo_partner_imports, integrations.odoo_partner_map;
DROP SCHEMA integrations;
DROP INDEX contacts.parties_email_lookup;
""")
