"""Durable update/uninstall values; all tenant history and business data retained."""

from alembic import op

revision = "0006_module_updates"
down_revision = "0005_module_lifecycle"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
ALTER TABLE module_engine.operations DROP CONSTRAINT operations_action_check;
ALTER TABLE module_engine.operations ADD CONSTRAINT operations_action_check
 CHECK(action IN ('install','configure','activate','suspend','update','uninstall','recover'));
ALTER TABLE module_engine.installations DROP CONSTRAINT installations_state_check;
ALTER TABLE module_engine.installations ADD CONSTRAINT installations_state_check CHECK(state IN
 ('INSTALLING','CONFIGURING','ACTIVATING','SUSPENDING','UPDATING','UNINSTALLING',
  'INSTALLED','ACTIVE','SUSPENDED','FAILED','UNINSTALLED'));
INSERT INTO platform.module_schema_revisions VALUES ('0006_module_updates');
""")


def downgrade() -> None:
    op.execute("""
ALTER TABLE module_engine.operations DROP CONSTRAINT operations_action_check;
ALTER TABLE module_engine.operations ADD CONSTRAINT operations_action_check
 CHECK(action IN ('install','configure','activate','suspend','recover'));
ALTER TABLE module_engine.installations DROP CONSTRAINT installations_state_check;
ALTER TABLE module_engine.installations ADD CONSTRAINT installations_state_check CHECK(state IN
 ('INSTALLING','CONFIGURING','ACTIVATING','SUSPENDING','INSTALLED','ACTIVE','SUSPENDED',
  'FAILED','UNINSTALLED'));
DELETE FROM platform.module_schema_revisions WHERE revision='0006_module_updates';
""")
