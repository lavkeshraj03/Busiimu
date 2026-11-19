"""Deploy nullable category storage globally; only reviewed tenant DML assigns old data."""

from alembic import op

revision = "0007_workspace_notes_category"
down_revision = "0006_module_updates"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
ALTER TABLE workspace_notes.notes ADD COLUMN category text
 CHECK(category IS NULL OR category IN ('general','project'));
GRANT UPDATE(category) ON workspace_notes.notes TO busiimu_runtime;
INSERT INTO platform.module_schema_revisions VALUES ('0007_workspace_notes_category');
""")


def downgrade() -> None:
    # Never silently discard successfully upgraded data or retained v2 lineage.
    op.execute("""
DO $$ BEGIN
 IF EXISTS(SELECT 1 FROM workspace_notes.notes WHERE category IS NOT NULL)
 OR EXISTS(SELECT 1 FROM module_engine.applied_steps
           WHERE step_id='workspace_notes.upgrade.v2') THEN
  RAISE EXCEPTION 'Retained category data requires a forward repair';
 END IF;
END $$;
ALTER TABLE workspace_notes.notes DROP COLUMN category;
DELETE FROM platform.module_schema_revisions WHERE revision='0007_workspace_notes_category';
""")
