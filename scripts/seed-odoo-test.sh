#!/bin/sh
# Run only on the disposable CI Odoo service. Print only the ephemeral key to the caller.
set -eu
test "${RUN_INTEGRATION:-}" = 1
test "${TEST_ODOO_DATABASE:-}" = odoo_connector_test
test -n "${ODOO_CONTAINER:-}"
docker exec "$ODOO_CONTAINER" sh -c '
  exec odoo -d odoo_connector_test -i base --without-demo=all --stop-after-init     --db_host="$HOST" --db_user="$USER" --db_password="$PASSWORD"
' >&2
token_output=$(docker exec -i "$ODOO_CONTAINER" sh -c '
  exec odoo shell -d odoo_connector_test --no-http     --db_host="$HOST" --db_user="$USER" --db_password="$PASSWORD"
' <<'PY'
from datetime import timedelta

from odoo import fields

assert env.cr.dbname == "odoo_connector_test"
partner = env["res.partner"].create({
    "name": "Busiimu disposable Odoo partner",
    "email": "disposable-odoo@example.test",
    "is_company": True,
})
key = env["res.users.apikeys"].with_user(env.ref("base.user_admin"))._generate(
    "rpc", "Disposable connector verification", fields.Datetime.now() + timedelta(hours=1)
)
env.cr.commit()
print("ODOO_FIXTURE_TOKEN=" + key)
PY
)
token=$(printf '%s\n' "$token_output" | sed -n 's/^ODOO_FIXTURE_TOKEN=\([A-Za-z0-9]*\)$/\1/p')
test -n "$token"
printf '%s\n' "$token"
