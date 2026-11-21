#!/bin/sh
set -eu

if [ "${#BUSIIMU_ERP_INITIAL_PASSWORD}" -lt 16 ]; then
    echo "The initial ERP administrator password must be at least 16 characters." >&2
    exit 1
fi

/entrypoint.sh odoo --no-http --stop-after-init --without-demo \
    --init=busiimu_brand,contacts,crm,sale_management,sale_stock,purchase_stock,account \
    --update=busiimu_brand
/entrypoint.sh odoo shell --no-http < /mnt/busiimu/bootstrap.py
