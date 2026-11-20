"""Deploy the CRM, Sales, Inventory and Accounting schemas for Phase 5."""

from alembic import op

revision = "0010_commercial_workflow"
down_revision = "0009_business_foundation"
branch_labels = None
depends_on = None

TABLES = {
    "crm.leads": """
        display_name text NOT NULL CHECK (length(display_name) BETWEEN 1 AND 160),
        party_id uuid NOT NULL,
        active boolean NOT NULL,
        qualified boolean NOT NULL,
        version bigint NOT NULL DEFAULT 1 CHECK(version>0),
        FOREIGN KEY (tenant_id,party_id) REFERENCES contacts.parties(tenant_id,id)
    """,
    "crm.opportunities": """
        display_name text NOT NULL CHECK (length(display_name) BETWEEN 1 AND 160),
        lead_id uuid NOT NULL,
        active boolean NOT NULL,
        won boolean NOT NULL DEFAULT false,
        version bigint NOT NULL DEFAULT 1 CHECK(version>0),
        UNIQUE (tenant_id,lead_id),
        FOREIGN KEY (tenant_id,lead_id) REFERENCES crm.leads(tenant_id,id)
    """,
    "sales.quotations": """
        opportunity_id uuid NOT NULL,
        customer_id uuid NOT NULL,
        customer_name text NOT NULL,
        branch_id uuid NOT NULL,
        company_id uuid NOT NULL,
        currency_id uuid NOT NULL,
        currency_code text NOT NULL CHECK(currency_code ~ '^[A-Z]{3}$'),
        minor_units smallint NOT NULL CHECK(minor_units BETWEEN 0 AND 9),
        amount numeric(31,9) NOT NULL CHECK(amount>0),
        FOREIGN KEY (tenant_id,opportunity_id) REFERENCES crm.opportunities(tenant_id,id),
        FOREIGN KEY (tenant_id,customer_id) REFERENCES contacts.parties(tenant_id,id),
        FOREIGN KEY (tenant_id,branch_id) REFERENCES organization.branches(tenant_id,id),
        FOREIGN KEY (tenant_id,company_id) REFERENCES organization.companies(tenant_id,id),
        FOREIGN KEY (tenant_id,currency_id) REFERENCES reference_data.currencies(tenant_id,id)
    """,
    "sales.quotation_lines": """
        quotation_id uuid NOT NULL,
        position smallint NOT NULL CHECK(position BETWEEN 1 AND 50),
        variant_id uuid NOT NULL,
        sku text NOT NULL,
        display_name text NOT NULL,
        unit_code text NOT NULL,
        quantity numeric(18,6) NOT NULL CHECK(quantity>0),
        unit_price numeric(18,6) NOT NULL CHECK(unit_price>=0),
        amount numeric(31,9) NOT NULL CHECK(amount>=0),
        UNIQUE (tenant_id,quotation_id,position),
        UNIQUE (tenant_id,quotation_id,variant_id),
        FOREIGN KEY (tenant_id,quotation_id) REFERENCES sales.quotations(tenant_id,id),
        FOREIGN KEY (tenant_id,variant_id) REFERENCES catalogue.variants(tenant_id,id)
    """,
    "sales.orders": """
        quotation_id uuid NOT NULL,
        state text NOT NULL DEFAULT 'confirmed' CHECK(state IN ('confirmed','reserved','shipped')),
        version bigint NOT NULL DEFAULT 1 CHECK(version>0),
        UNIQUE (tenant_id,quotation_id),
        FOREIGN KEY (tenant_id,quotation_id) REFERENCES sales.quotations(tenant_id,id)
    """,
    "inventory.warehouses": """
        display_name text NOT NULL CHECK(length(display_name) BETWEEN 1 AND 160),
        code text NOT NULL CHECK(code ~ '^[A-Z0-9][A-Z0-9._-]{0,31}$'),
        company_id uuid NOT NULL,
        active boolean NOT NULL,
        version bigint NOT NULL DEFAULT 1 CHECK(version>0),
        UNIQUE (tenant_id,company_id,code),
        FOREIGN KEY (tenant_id,company_id) REFERENCES organization.companies(tenant_id,id)
    """,
    "inventory.positions": """
        warehouse_id uuid NOT NULL,
        variant_id uuid NOT NULL,
        on_hand numeric(24,6) NOT NULL CHECK(on_hand>=0),
        reserved numeric(24,6) NOT NULL CHECK(reserved>=0 AND reserved<=on_hand),
        UNIQUE (tenant_id,warehouse_id,variant_id),
        FOREIGN KEY (tenant_id,warehouse_id) REFERENCES inventory.warehouses(tenant_id,id),
        FOREIGN KEY (tenant_id,variant_id) REFERENCES catalogue.variants(tenant_id,id)
    """,
    "inventory.movements": """
        position_id uuid NOT NULL,
        order_id uuid,
        kind text NOT NULL,
        quantity numeric(18,6) NOT NULL,
        CHECK ((kind='receipt' AND quantity>0 AND order_id IS NULL)
            OR (kind='shipment' AND quantity<0 AND order_id IS NOT NULL)),
        UNIQUE (tenant_id,order_id,position_id),
        FOREIGN KEY (tenant_id,position_id) REFERENCES inventory.positions(tenant_id,id),
        FOREIGN KEY (tenant_id,order_id) REFERENCES sales.orders(tenant_id,id)
    """,
    "inventory.reservations": """
        order_id uuid NOT NULL,
        warehouse_id uuid NOT NULL,
        state text NOT NULL CHECK(state IN ('reserved','released','shipped')),
        FOREIGN KEY (tenant_id,order_id) REFERENCES sales.orders(tenant_id,id),
        FOREIGN KEY (tenant_id,warehouse_id) REFERENCES inventory.warehouses(tenant_id,id)
    """,
    "inventory.reservation_lines": """
        reservation_id uuid NOT NULL,
        position_id uuid NOT NULL,
        quantity numeric(18,6) NOT NULL CHECK(quantity>0),
        UNIQUE (tenant_id,reservation_id,position_id),
        FOREIGN KEY (tenant_id,reservation_id) REFERENCES inventory.reservations(tenant_id,id),
        FOREIGN KEY (tenant_id,position_id) REFERENCES inventory.positions(tenant_id,id)
    """,
    "accounting.accounts": """
        display_name text NOT NULL CHECK(length(display_name) BETWEEN 1 AND 160),
        code text NOT NULL CHECK(code ~ '^[A-Z0-9][A-Z0-9._-]{0,31}$'),
        company_id uuid NOT NULL,
        role text NOT NULL CHECK(role IN ('receivable','revenue','cash')),
        active boolean NOT NULL,
        version bigint NOT NULL DEFAULT 1 CHECK(version>0),
        UNIQUE (tenant_id,company_id,code),
        UNIQUE (tenant_id,company_id,role),
        UNIQUE (tenant_id,company_id,id),
        FOREIGN KEY (tenant_id,company_id) REFERENCES organization.companies(tenant_id,id)
    """,
    "accounting.invoices": """
        order_id uuid NOT NULL,
        company_id uuid NOT NULL,
        customer_id uuid NOT NULL,
        customer_name text NOT NULL,
        currency_id uuid NOT NULL,
        currency_code text NOT NULL CHECK(currency_code ~ '^[A-Z]{3}$'),
        minor_units smallint NOT NULL CHECK(minor_units BETWEEN 0 AND 9),
        amount numeric(31,9) NOT NULL CHECK(amount>0),
        receivable_account_id uuid NOT NULL,
        UNIQUE (tenant_id,order_id),
        UNIQUE (tenant_id,company_id,id),
        FOREIGN KEY (tenant_id,order_id) REFERENCES sales.orders(tenant_id,id),
        FOREIGN KEY (tenant_id,company_id) REFERENCES organization.companies(tenant_id,id),
        FOREIGN KEY (tenant_id,customer_id) REFERENCES contacts.parties(tenant_id,id),
        FOREIGN KEY (tenant_id,currency_id) REFERENCES reference_data.currencies(tenant_id,id),
        FOREIGN KEY (tenant_id,company_id,receivable_account_id)
            REFERENCES accounting.accounts(tenant_id,company_id,id)
    """,
    "accounting.payments": """
        invoice_id uuid NOT NULL,
        amount numeric(31,9) NOT NULL CHECK(amount>0),
        UNIQUE (tenant_id,invoice_id,id),
        FOREIGN KEY (tenant_id,invoice_id) REFERENCES accounting.invoices(tenant_id,id)
    """,
    "accounting.journals": """
        invoice_id uuid NOT NULL,
        company_id uuid NOT NULL,
        payment_id uuid,
        debit_account_id uuid NOT NULL,
        credit_account_id uuid NOT NULL CHECK(credit_account_id<>debit_account_id),
        amount numeric(31,9) NOT NULL CHECK(amount>0),
        UNIQUE NULLS NOT DISTINCT (tenant_id,invoice_id,payment_id),
        FOREIGN KEY (tenant_id,company_id,invoice_id)
            REFERENCES accounting.invoices(tenant_id,company_id,id),
        FOREIGN KEY (tenant_id,invoice_id,payment_id)
            REFERENCES accounting.payments(tenant_id,invoice_id,id),
        FOREIGN KEY (tenant_id,company_id,debit_account_id)
            REFERENCES accounting.accounts(tenant_id,company_id,id),
        FOREIGN KEY (tenant_id,company_id,credit_account_id)
            REFERENCES accounting.accounts(tenant_id,company_id,id)
    """,
}
SCHEMAS = ("crm", "sales", "inventory", "accounting")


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
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 UNIQUE (tenant_id,id),
 {definition}
);
CREATE INDEX ON {table} (tenant_id,created_at,id);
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
GRANT UPDATE(display_name,active,qualified,version) ON crm.leads TO busiimu_runtime;
GRANT UPDATE(display_name,active,won,version) ON crm.opportunities TO busiimu_runtime;
GRANT UPDATE(state,version) ON sales.orders TO busiimu_runtime;
GRANT UPDATE(display_name,active,version) ON inventory.warehouses,accounting.accounts
 TO busiimu_runtime;
GRANT UPDATE(on_hand,reserved) ON inventory.positions TO busiimu_runtime;
GRANT UPDATE(state) ON inventory.reservations TO busiimu_runtime;
CREATE UNIQUE INDEX on inventory.reservations(tenant_id,order_id) WHERE state='reserved';
CREATE INDEX ON inventory.reservation_lines(tenant_id,reservation_id);
CREATE INDEX ON inventory.movements(tenant_id,position_id,created_at,id);
CREATE INDEX ON accounting.payments(tenant_id,invoice_id);
""")


def downgrade() -> None:
    rows = " OR ".join(f"EXISTS(SELECT 1 FROM {table})" for table in TABLES)
    op.execute(f"""
DO $$ BEGIN
 IF {rows} THEN
  RAISE EXCEPTION 'Retained commercial workflow data requires a forward repair';
 END IF;
END $$;
""")
    for table in reversed(TABLES):
        op.execute(f"DROP TABLE {table}")
    for schema in reversed(SCHEMAS):
        op.execute(f"DROP SCHEMA {schema}")
