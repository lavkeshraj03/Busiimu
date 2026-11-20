"""Provision restricted role logins after controlled migrations; never log passwords."""

import os

import psycopg
from psycopg import sql


def main() -> None:
    url = os.environ["MIGRATION_DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://", 1)
    with psycopg.connect(url) as connection:
        # Refuse an unexpectedly elevated pre-existing role; never silently bless it.
        roles = [
            "busiimu_identity_runtime",
            "busiimu_mail_runtime",
            "busiimu_tenant_bootstrap",
            "busiimu_proof_reader",
            "busiimu_event_runtime",
        ]
        unsafe = connection.execute(
            """SELECT count(*) FROM pg_roles
          WHERE rolname=ANY(%s) AND (rolsuper OR rolcreatedb OR rolcreaterole
          OR rolreplication OR rolbypassrls
          OR (rolname IN ('busiimu_tenant_bootstrap','busiimu_proof_reader') AND rolcanlogin))""",
            (roles,),
        ).fetchone()
        membership = connection.execute(
            """SELECT count(*) FROM pg_auth_members m
          JOIN pg_roles r ON r.oid=m.member OR r.oid=m.roleid
          WHERE r.rolname=ANY(%s)""",
            (roles,),
        ).fetchone()
        if unsafe is None or unsafe[0] or membership is None or membership[0]:
            raise ValueError("Unexpected privileges on restricted platform roles")
        for role, variable in (
            ("busiimu_identity_runtime", "IDENTITY_DATABASE_PASSWORD"),
            ("busiimu_mail_runtime", "MAIL_DATABASE_PASSWORD"),
            ("busiimu_event_runtime", "EVENT_DATABASE_PASSWORD"),
        ):
            password = (
                os.environ.get(variable, "")
                if role == "busiimu_event_runtime"
                else os.environ[variable]
            )
            if role == "busiimu_event_runtime" and not password:
                continue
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
