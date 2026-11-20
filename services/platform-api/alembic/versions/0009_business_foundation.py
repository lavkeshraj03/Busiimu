"""Complete the Phase 4 company, reference data and product catalogue schemas."""

from alembic import op

revision = "0009_business_foundation"
down_revision = "0008_contacts"
branch_labels = None
depends_on = None

TABLES = {
    "organization.companies": """
        code text NOT NULL CHECK (code ~ '^[A-Z0-9][A-Z0-9._-]{0,31}$'),
        UNIQUE (tenant_id,code)
    """,
    "organization.branches": """
        company_id uuid NOT NULL,
        code text NOT NULL CHECK (code ~ '^[A-Z0-9][A-Z0-9._-]{0,31}$'),
        UNIQUE (tenant_id,company_id,code),
        FOREIGN KEY (tenant_id,company_id) REFERENCES organization.companies(tenant_id,id)
    """,
    "reference_data.units": """
        code text NOT NULL CHECK (code ~ '^[A-Z0-9][A-Z0-9._-]{0,31}$'),
        symbol text CHECK (length(symbol) BETWEEN 1 AND 24),
        UNIQUE (tenant_id,code)
    """,
    "reference_data.currencies": """
        code text NOT NULL CHECK (code ~ '^[A-Z]{3}$'),
        minor_units smallint NOT NULL CHECK (minor_units BETWEEN 0 AND 9),
        UNIQUE (tenant_id,code)
    """,
    "reference_data.tax_references": """
        code text NOT NULL CHECK (code ~ '^[A-Z0-9][A-Z0-9._-]{0,31}$'),
        jurisdiction text NOT NULL CHECK (length(btrim(jurisdiction)) BETWEEN 1 AND 80),
        UNIQUE (tenant_id,jurisdiction,code)
    """,
    "catalogue.products": """
        code text NOT NULL CHECK (code ~ '^[A-Z0-9][A-Z0-9._-]{0,31}$'),
        description text CHECK (length(description) BETWEEN 1 AND 2000),
        unit_id uuid NOT NULL,
        tax_reference_id uuid,
        UNIQUE (tenant_id,code),
        FOREIGN KEY (tenant_id,unit_id) REFERENCES reference_data.units(tenant_id,id),
        FOREIGN KEY (tenant_id,tax_reference_id)
            REFERENCES reference_data.tax_references(tenant_id,id)
    """,
    "catalogue.variants": """
        sku text NOT NULL CHECK (sku ~ '^[A-Z0-9][A-Z0-9._-]{0,31}$'),
        product_id uuid NOT NULL,
        attributes jsonb NOT NULL CHECK (jsonb_typeof(attributes)='object'),
        UNIQUE (tenant_id,sku),
        FOREIGN KEY (tenant_id,product_id) REFERENCES catalogue.products(tenant_id,id)
    """,
}

SCHEMAS = ("organization", "reference_data", "catalogue")


def upgrade() -> None:
    for schema in SCHEMAS:
        op.execute(f"""
CREATE SCHEMA {schema};
REVOKE ALL ON SCHEMA {schema} FROM PUBLIC;
GRANT USAGE ON SCHEMA {schema} TO busiimu_runtime;
""")
    for table, definition in TABLES.items():
        op.execute(f"""
CREATE TABLE {table} (
 id uuid PRIMARY KEY,
 tenant_id uuid NOT NULL REFERENCES tenancy.organizations(id),
 display_name text NOT NULL CHECK (length(btrim(display_name)) BETWEEN 1 AND 160),
 active boolean NOT NULL,
 version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 UNIQUE (tenant_id,id),
 {definition}
);
CREATE INDEX ON {table} (tenant_id,display_name,id);
ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;
ALTER TABLE {table} FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_scope ON {table} TO busiimu_runtime
 USING (tenant_id=NULLIF(current_setting('app.tenant_id',true),'')::uuid
 AND NULLIF(current_setting('app.actor_id',true),'') IS NOT NULL)
 WITH CHECK (tenant_id=NULLIF(current_setting('app.tenant_id',true),'')::uuid
 AND NULLIF(current_setting('app.actor_id',true),'') IS NOT NULL);
GRANT SELECT,INSERT ON {table} TO busiimu_runtime;
""")
    op.execute("""
GRANT UPDATE(display_name,active,version) ON organization.companies,organization.branches,
 reference_data.currencies,reference_data.tax_references TO busiimu_runtime;
GRANT UPDATE(display_name,symbol,active,version) ON reference_data.units TO busiimu_runtime;
GRANT UPDATE(display_name,description,unit_id,tax_reference_id,active,version)
 ON catalogue.products TO busiimu_runtime;
GRANT UPDATE(display_name,attributes,active,version) ON catalogue.variants TO busiimu_runtime;
CREATE INDEX ON organization.branches (tenant_id,company_id,display_name,id);
CREATE INDEX ON catalogue.variants (tenant_id,product_id,display_name,id);
CREATE INDEX ON catalogue.products (tenant_id,unit_id);
CREATE INDEX ON catalogue.products (tenant_id,tax_reference_id);
""")


def downgrade() -> None:
    rows = " OR ".join(f"EXISTS(SELECT 1 FROM {table})" for table in TABLES)
    op.execute(f"""
DO $$ BEGIN
 IF {rows} THEN
  RAISE EXCEPTION 'Retained business foundation data requires a forward repair';
 END IF;
END $$;
""")
    for table in reversed(TABLES):
        op.execute(f"DROP TABLE {table}")
    for schema in reversed(SCHEMAS):
        op.execute(f"DROP SCHEMA {schema}")
