"""Wire Phase 5 domains through their owning application interfaces."""

from fastapi import APIRouter

from busiimu_platform.accounting import routes as accounting_routes
from busiimu_platform.accounting.service import accounts
from busiimu_platform.crm.records import leads, opportunities
from busiimu_platform.inventory import routes as inventory_routes
from busiimu_platform.inventory.service import warehouses
from busiimu_platform.sales import routes as sales_routes
from busiimu_platform.tenant_records import resource_router

router = APIRouter()
resources = (
    (leads, "crm"),
    (opportunities, "crm"),
    (warehouses, "inventory"),
    (accounts, "accounting"),
)
for resource, domain in resources:
    router.include_router(resource_router(resource, domain, domain))
for endpoints in (sales_routes.router, inventory_routes.router, accounting_routes.router):
    router.include_router(endpoints)

tables = (
    "crm.leads",
    "crm.opportunities",
    "sales.quotations",
    "sales.quotation_lines",
    "sales.orders",
    "inventory.warehouses",
    "inventory.positions",
    "inventory.movements",
    "inventory.reservations",
    "inventory.reservation_lines",
    "accounting.accounts",
    "accounting.invoices",
    "accounting.payments",
    "accounting.journals",
)
