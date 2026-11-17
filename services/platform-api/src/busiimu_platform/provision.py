"""Provision restricted role logins after controlled migrations; never log passwords."""

import os

import psycopg
from psycopg import sql


def main() -> None:
    url = os.environ["MIGRATION_DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://", 1)
    with psycopg.connect(url) as connection:
        for role, variable in (
            ("busiimu_identity_runtime", "IDENTITY_DATABASE_PASSWORD"),
            ("busiimu_mail_runtime", "MAIL_DATABASE_PASSWORD"),
        ):
            password = os.environ[variable]
            if len(password) < 16:
                raise ValueError("Role passwords must have at least 16 characters")
            connection.execute(
                sql.SQL("ALTER ROLE {} LOGIN PASSWORD {}").format(
                    sql.Identifier(role), sql.Literal(password)
                )
            )
            connection.execute(
                sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                    sql.Identifier(connection.info.dbname), sql.Identifier(role)
                )
            )
    print("Restricted identity and delivery logins provisioned.")


if __name__ == "__main__":
    main()
