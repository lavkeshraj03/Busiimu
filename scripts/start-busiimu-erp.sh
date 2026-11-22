#!/bin/sh
set -eu
cd "$(dirname "$0")/.."

# Carry existing database credentials forward before provisioning a new workspace.
if [ ! -f .env.erp ] && [ -f .env.odoo ]; then
    (umask 077; set -C; cat .env.odoo > .env.erp)
fi

if [ ! -f .env.erp ]; then
    (
        umask 077
        set -C
        pg_password=$(openssl rand -hex 24)
        app_password=$(openssl rand -hex 24)
        login_password=$(openssl rand -hex 24)
        printf 'BUSIIMU_ERP_POSTGRES_PASSWORD=%s\nBUSIIMU_ERP_DB_PASSWORD=%s\nBUSIIMU_ERP_INITIAL_PASSWORD=%s\n' \
            "$pg_password" "$app_password" "$login_password" > .env.erp
    )
fi

if ! grep -q '^BUSIIMU_META_KEY=' .env.erp; then
    (umask 077; printf '\nBUSIIMU_META_KEY=%s\n' "$(openssl rand -hex 32)" >> .env.erp)
fi

docker compose --env-file .env.erp -f compose.yaml up -d --build --wait --wait-timeout 900
address=$(docker compose --env-file .env.erp -f compose.yaml port erp 8069)
printf 'Busiimu ERP is ready at http://%s/busiimu\n' "$address"
echo "Sign in as admin. The initial password is in the ignored .env.erp file."
