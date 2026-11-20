"""Add tenant-owned parties, addresses and Contacts command receipts."""

from alembic import op

revision = "0008_contacts"
down_revision = "0007_workspace_notes_category"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
CREATE SCHEMA contacts;
REVOKE ALL ON SCHEMA contacts FROM PUBLIC;
GRANT USAGE ON SCHEMA contacts TO busiimu_runtime;
CREATE TABLE contacts.parties (
 id uuid PRIMARY KEY,
 tenant_id uuid NOT NULL REFERENCES tenancy.organizations(id),
 kind text NOT NULL CHECK (kind IN ('person','organization')),
 display_name text NOT NULL CHECK (length(btrim(display_name)) BETWEEN 1 AND 160),
 email text CHECK (length(email) BETWEEN 1 AND 320),
 phone text CHECK (length(phone) BETWEEN 1 AND 40),
 is_customer boolean NOT NULL,
 is_supplier boolean NOT NULL,
 active boolean NOT NULL,
 version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 UNIQUE (tenant_id,id)
);
CREATE INDEX parties_tenant_order ON contacts.parties (tenant_id,display_name,id);
CREATE TABLE contacts.addresses (
 id uuid PRIMARY KEY,
 tenant_id uuid NOT NULL,
 party_id uuid NOT NULL,
 label text NOT NULL CHECK (length(btrim(label)) BETWEEN 1 AND 80),
 line1 text NOT NULL CHECK (length(btrim(line1)) BETWEEN 1 AND 160),
 line2 text CHECK (length(line2) BETWEEN 1 AND 160),
 locality text CHECK (length(locality) BETWEEN 1 AND 120),
 region text CHECK (length(region) BETWEEN 1 AND 120),
 postal_code text CHECK (length(postal_code) BETWEEN 1 AND 24),
 country_code text NOT NULL CHECK (country_code ~ '^[A-Z]{2}$'),
 active boolean NOT NULL,
 version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 FOREIGN KEY (tenant_id,party_id) REFERENCES contacts.parties(tenant_id,id)
);
CREATE INDEX addresses_party_order ON contacts.addresses (tenant_id,party_id,created_at,id);
CREATE TABLE contacts.command_receipts (
 tenant_id uuid NOT NULL REFERENCES tenancy.organizations(id),
 actor_id uuid NOT NULL,
 operation text NOT NULL CHECK (operation IN ('party.created','address.created')),
 key text NOT NULL CHECK (length(key) BETWEEN 1 AND 128),
 request_hash text NOT NULL CHECK (length(request_hash)=64),
 resource_id uuid NOT NULL,
 PRIMARY KEY (tenant_id,actor_id,operation,key)
);
""")
    for table in ("parties", "addresses", "command_receipts"):
        actor_scope = (
            "actor_id=NULLIF(current_setting('app.actor_id',true),'')::uuid"
            if table == "command_receipts"
            else "NULLIF(current_setting('app.actor_id',true),'') IS NOT NULL"
        )
        op.execute(f"""
ALTER TABLE contacts.{table} ENABLE ROW LEVEL SECURITY;
ALTER TABLE contacts.{table} FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_scope ON contacts.{table} TO busiimu_runtime
 USING (tenant_id=NULLIF(current_setting('app.tenant_id',true),'')::uuid
 AND {actor_scope})
 WITH CHECK (tenant_id=NULLIF(current_setting('app.tenant_id',true),'')::uuid
 AND {actor_scope});
GRANT SELECT,INSERT ON contacts.{table} TO busiimu_runtime;
""")
    op.execute("""
GRANT UPDATE(display_name,email,phone,is_customer,is_supplier,active,version)
 ON contacts.parties TO busiimu_runtime;
GRANT UPDATE(label,line1,line2,locality,region,postal_code,country_code,active,version)
 ON contacts.addresses TO busiimu_runtime;
""")


def downgrade() -> None:
    op.execute("""
DO $$ BEGIN
 IF EXISTS(SELECT 1 FROM contacts.parties) OR EXISTS(SELECT 1 FROM contacts.addresses)
 OR EXISTS(SELECT 1 FROM contacts.command_receipts) THEN
  RAISE EXCEPTION 'Retained Contacts data requires a forward repair';
 END IF;
END $$;
DROP TABLE contacts.command_receipts, contacts.addresses, contacts.parties;
DROP SCHEMA contacts;
""")
