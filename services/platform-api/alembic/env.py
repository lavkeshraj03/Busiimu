import os

from sqlalchemy import create_engine, pool

from alembic import context

# Migration credentials are deliberately separate from the runtime Settings model.
url = os.environ["MIGRATION_DATABASE_URL"]
if not url.startswith("postgresql+psycopg://"):
    raise ValueError("MIGRATION_DATABASE_URL must use postgresql+psycopg")

if context.is_offline_mode():
    context.configure(url=url, literal_binds=True, dialect_opts={"paramstyle": "named"})
    with context.begin_transaction():
        context.run_migrations()
else:
    engine = create_engine(url, poolclass=pool.NullPool, hide_parameters=True)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=None)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()
