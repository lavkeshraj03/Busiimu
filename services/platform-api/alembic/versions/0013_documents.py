"""Tenant-owned document metadata and searchable text chunks."""

from alembic import op

revision = "0013_documents"
down_revision = "0012_odoo_partner_imports"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
CREATE SCHEMA knowledge;
REVOKE ALL ON SCHEMA knowledge FROM PUBLIC;
GRANT USAGE ON SCHEMA knowledge TO busiimu_runtime;
CREATE TABLE knowledge.documents (
 tenant_id uuid NOT NULL REFERENCES tenancy.organizations(id),
 id uuid NOT NULL,
 created_by uuid NOT NULL,
 request_key text NOT NULL CHECK(length(request_key) BETWEEN 1 AND 128),
 content_hash text NOT NULL CHECK(length(content_hash)=64),
 filename text CHECK(length(filename) BETWEEN 1 AND 120),
 state text NOT NULL DEFAULT 'pending' CHECK(state IN ('pending','ready','deleting','deleted')),
 pipeline_version integer NOT NULL DEFAULT 1 CHECK(pipeline_version>0),
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 CHECK ((filename IS NULL)=(state='deleted')),
 PRIMARY KEY(tenant_id,id),
 UNIQUE(tenant_id,created_by,request_key)
);
CREATE INDEX ON knowledge.documents(tenant_id,state,created_at,id);
CREATE TABLE knowledge.chunks (
 tenant_id uuid NOT NULL,
 document_id uuid NOT NULL,
 ordinal integer NOT NULL CHECK(ordinal>0),
 first_line integer NOT NULL CHECK(first_line>0),
 line_count integer NOT NULL CHECK(line_count BETWEEN 1 AND 20),
 body text NOT NULL CHECK(length(body) BETWEEN 1 AND 2400),
 keywords tsvector GENERATED ALWAYS AS (to_tsvector('simple'::regconfig,body)) STORED,
 PRIMARY KEY(tenant_id,document_id,ordinal),
 FOREIGN KEY(tenant_id,document_id) REFERENCES knowledge.documents(tenant_id,id)
);
CREATE INDEX ON knowledge.chunks USING gin(keywords);
GRANT SELECT,INSERT,UPDATE(state,filename) ON knowledge.documents TO busiimu_runtime;
GRANT SELECT,INSERT,DELETE ON knowledge.chunks TO busiimu_runtime;
""")
    for table in ("documents", "chunks"):
        op.execute(f"""
ALTER TABLE knowledge.{table} ENABLE ROW LEVEL SECURITY;
ALTER TABLE knowledge.{table} FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_knowledge ON knowledge.{table} TO busiimu_runtime
 USING (tenant_id=NULLIF(current_setting('app.tenant_id',true),'')::uuid
 AND NULLIF(current_setting('app.actor_id',true),'') IS NOT NULL)
 WITH CHECK (tenant_id=NULLIF(current_setting('app.tenant_id',true),'')::uuid
 AND NULLIF(current_setting('app.actor_id',true),'') IS NOT NULL);
""")


def downgrade() -> None:
    op.execute("""
DO $$ BEGIN
 IF EXISTS(SELECT 1 FROM knowledge.documents) THEN
  RAISE EXCEPTION 'Retained document state requires a forward repair';
 END IF;
END $$;
DROP TABLE knowledge.chunks, knowledge.documents;
DROP SCHEMA knowledge;
""")
