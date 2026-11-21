#!/bin/sh
set -eu
cd "$(dirname "$0")/.."

if [ ! -f .env.odoo ]; then
    (
        umask 077
        set -C
        pg_password=$(openssl rand -hex 24)
        app_password=$(openssl rand -hex 24)
        login_password=$(openssl rand -hex 24)
        printf 'BUSIIMU_ERP_POSTGRES_PASSWORD=%s\nBUSIIMU_ERP_DB_PASSWORD=%s\nBUSIIMU_ERP_INITIAL_PASSWORD=%s\n' \
            "$pg_password" "$app_password" "$login_password" > .env.odoo
    )
fi

docker compose --env-file .env.odoo -f compose.odoo.yaml up -d --wait --wait-timeout 900
echo "Busiimu ERP is ready. Its address is shown below."
docker compose --env-file .env.odoo -f compose.odoo.yaml port erp 8069
echo "Sign in as admin. The initial password is in the ignored .env.odoo file."
