"""Compose the approved Phase 4 domains in the existing Platform API."""

from fastapi import APIRouter

from busiimu_platform.catalogue import records as catalogue
from busiimu_platform.organization import structure
from busiimu_platform.reference_data import records as reference
from busiimu_platform.tenant_records import resource_router

router = APIRouter()
groups = (
    ("organization.structure", "organization structure", (structure.companies, structure.branches)),
    (
        "reference_data",
        "reference data",
        (reference.units, reference.currencies, reference.tax_references),
    ),
    ("catalogue", "product catalogue", (catalogue.products, catalogue.variants)),
)
resources = tuple(resource for _, _, group in groups for resource in group)
for permission, tag, group in groups:
    for resource in group:
        router.include_router(resource_router(resource, permission, tag))
