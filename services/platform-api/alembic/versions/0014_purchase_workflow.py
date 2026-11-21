"""Deploy tenant-scoped purchase orders and their warehouse receipt history."""

from alembic import op

revision = "0014_purchase_workflow"
down_revision = "0013_documents"
branch_labels = None
depends_on = None

TABLES = ("orders", "order_lines", "receipts", "receipt_lines")


def upgrade() -> None:
    op.execute("""
CREATE SCHEMA purchase;
REVOKE ALL ON SCHEMA purchase FROM PUBLIC;
GRANT USAGE ON SCHEMA purchase TO busiimu_runtime;

CREATE TABLE purchase.orders (
    tenant_id uuid NOT NULL REFERENCES tenancy.organizations(id),
    id uuid NOT NULL,
    supplier_id uuid NOT NULL,
    supplier_name text NOT NULL,
    branch_id uuid NOT NULL,
    company_id uuid NOT NULL,
    warehouse_id uuid NOT NULL,
    currency_id uuid NOT NULL,
    currency_code text NOT NULL CHECK(currency_code ~ '^[A-Z]{3}$'),
    minor_units smallint NOT NULL CHECK(minor_units BETWEEN 0 AND 9),
    amount numeric(31,9) NOT NULL CHECK(amount > 0),
    state text NOT NULL DEFAULT 'draft'
        CHECK(state IN ('draft','confirmed','partially_received','received','cancelled')),
    version bigint NOT NULL DEFAULT 1 CHECK(version > 0),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (tenant_id,id),
    FOREIGN KEY (tenant_id,supplier_id) REFERENCES contacts.parties(tenant_id,id),
    FOREIGN KEY (tenant_id,branch_id) REFERENCES organization.branches(tenant_id,id),
    FOREIGN KEY (tenant_id,company_id) REFERENCES organization.companies(tenant_id,id),
    FOREIGN KEY (tenant_id,warehouse_id) REFERENCES inventory.warehouses(tenant_id,id),
    FOREIGN KEY (tenant_id,currency_id) REFERENCES reference_data.currencies(tenant_id,id)
);
CREATE INDEX ON purchase.orders(tenant_id,created_at DESC,id);

CREATE TABLE purchase.order_lines (
    tenant_id uuid NOT NULL,
    order_id uuid NOT NULL,
    id uuid NOT NULL,
    position smallint NOT NULL CHECK(position BETWEEN 1 AND 50),
    variant_id uuid NOT NULL,
    sku text NOT NULL,
    display_name text NOT NULL,
    unit_code text NOT NULL,
    quantity numeric(18,6) NOT NULL CHECK(quantity > 0),
    unit_price numeric(18,6) NOT NULL CHECK(unit_price >= 0),
    amount numeric(31,9) NOT NULL CHECK(amount >= 0),
    PRIMARY KEY (tenant_id,order_id,id),
    UNIQUE (tenant_id,order_id,position),
    UNIQUE (tenant_id,order_id,variant_id),
    FOREIGN KEY (tenant_id,order_id) REFERENCES purchase.orders(tenant_id,id),
    FOREIGN KEY (tenant_id,variant_id) REFERENCES catalogue.variants(tenant_id,id)
);

CREATE TABLE purchase.receipts (
    tenant_id uuid NOT NULL,
    order_id uuid NOT NULL,
    id uuid NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (tenant_id,order_id,id),
    FOREIGN KEY (tenant_id,order_id) REFERENCES purchase.orders(tenant_id,id)
);
CREATE INDEX ON purchase.receipts(tenant_id,order_id,created_at DESC,id);

CREATE TABLE purchase.receipt_lines (
    tenant_id uuid NOT NULL,
    order_id uuid NOT NULL,
    receipt_id uuid NOT NULL,
    order_line_id uuid NOT NULL,
    movement_id uuid NOT NULL,
    quantity numeric(18,6) NOT NULL CHECK(quantity > 0),
    PRIMARY KEY (tenant_id,order_id,receipt_id,order_line_id),
    UNIQUE (tenant_id,movement_id),
    FOREIGN KEY (tenant_id,order_id,receipt_id) REFERENCES purchase.receipts(tenant_id,order_id,id),
    FOREIGN KEY (tenant_id,order_id,order_line_id)
        REFERENCES purchase.order_lines(tenant_id,order_id,id),
    FOREIGN KEY (tenant_id,movement_id) REFERENCES inventory.movements(tenant_id,id)
);
CREATE INDEX ON purchase.receipt_lines(tenant_id,order_id,order_line_id);

GRANT SELECT, INSERT ON purchase.orders, purchase.order_lines, purchase.receipts,
    purchase.receipt_lines TO busiimu_runtime;
GRANT UPDATE (state,version) ON purchase.orders TO busiimu_runtime;
""")
    for table in TABLES:
        op.execute(f"""
ALTER TABLE purchase.{table} ENABLE ROW LEVEL SECURITY;
ALTER TABLE purchase.{table} FORCE ROW LEVEL SECURITY;
CREATE POLICY purchase_tenant ON purchase.{table} TO busiimu_runtime
 USING (tenant_id=NULLIF(current_setting('app.tenant_id',true),'')::uuid
 AND NULLIF(current_setting('app.actor_id',true),'') IS NOT NULL)
 WITH CHECK (tenant_id=NULLIF(current_setting('app.tenant_id',true),'')::uuid
 AND NULLIF(current_setting('app.actor_id',true),'') IS NOT NULL);
""")


def downgrade() -> None:
    op.execute("""
DO $$ BEGIN
 IF EXISTS(SELECT 1 FROM purchase.orders) THEN
  RAISE EXCEPTION 'Retained purchase orders require a forward repair';
 END IF;
END $$;
DROP TABLE purchase.receipt_lines, purchase.receipts, purchase.order_lines, purchase.orders;
DROP SCHEMA purchase;
""")
