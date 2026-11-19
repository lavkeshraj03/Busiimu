"""Allow durable activation and suspension without changing existing module data."""

from alembic import op

revision = "0005_module_lifecycle"
down_revision = "0004_workspace_notes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
ALTER TABLE module_engine.operations DROP CONSTRAINT operations_action_check;
ALTER TABLE module_engine.operations ADD CONSTRAINT operations_action_check
 CHECK(action IN ('install','configure','activate','suspend','recover'));
ALTER TABLE module_engine.installations DROP CONSTRAINT installations_state_check;
ALTER TABLE module_engine.installations ADD CONSTRAINT installations_state_check CHECK(state IN
 ('INSTALLING','CONFIGURING','ACTIVATING','SUSPENDING','INSTALLED','ACTIVE','SUSPENDED',
  'FAILED','UNINSTALLED'));
INSERT INTO platform.module_schema_revisions VALUES ('0005_module_lifecycle');
""")


def downgrade() -> None:
    # Test-only rollback refuses incompatible retained operation history instead of erasing it.
    op.execute("""
ALTER TABLE module_engine.operations DROP CONSTRAINT operations_action_check;
ALTER TABLE module_engine.operations ADD CONSTRAINT operations_action_check
 CHECK(action IN ('install','configure','recover'));
ALTER TABLE module_engine.installations DROP CONSTRAINT installations_state_check;
ALTER TABLE module_engine.installations ADD CONSTRAINT installations_state_check CHECK(state IN
 ('INSTALLING','CONFIGURING','INSTALLED','ACTIVE','SUSPENDED','FAILED','UNINSTALLED'));
DELETE FROM platform.module_schema_revisions WHERE revision='0005_module_lifecycle';
""")
