"""Clear only explicitly selected disposable fixtures before a destructive baseline rehearsal."""

import os
from urllib.parse import urlsplit


def main():
    if (
        os.environ.get("RUN_INTEGRATION") != "1"
        or os.environ.get("POSTGRES_DB") != "busiimu_test"
    ):
        raise SystemExit(
            "Fixture reset requires RUN_INTEGRATION=1 and POSTGRES_DB=busiimu_test"
        )
    url = os.environ.get("MIGRATION_DATABASE_URL", "")
    parsed = urlsplit(url)
    if parsed.scheme != "postgresql+psycopg" or parsed.path != "/busiimu_test":
        raise SystemExit("Fixture reset requires the disposable migration database")
    import psycopg

    with psycopg.connect(
        url.replace("postgresql+psycopg:", "postgresql:", 1)
    ) as connection:
        if connection.info.dbname != "busiimu_test":
            raise SystemExit("Connected database is not disposable; refusing reset")
        connection.execute(
            "TRUNCATE identity.users,audit.events,notifications.delivery_outbox CASCADE"
        )
    print("Disposable integration fixtures cleared for baseline rehearsal.")


if __name__ == "__main__":
    main()
