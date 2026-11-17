"""Create an empty foundation marker; no business models.

The marker lets readiness verify the controlled release migration has run.
"""

from alembic import op

revision = "0001_foundation"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA platform")
    op.execute("CREATE TABLE platform.foundation (id integer PRIMARY KEY CHECK (id = 1))")
    op.execute("INSERT INTO platform.foundation (id) VALUES (1)")
    op.execute("GRANT USAGE ON SCHEMA platform TO busiimu_runtime")
    op.execute("GRANT SELECT ON platform.foundation TO busiimu_runtime")


def downgrade() -> None:
    op.execute("DROP TABLE platform.foundation")
    op.execute("DROP SCHEMA platform")
