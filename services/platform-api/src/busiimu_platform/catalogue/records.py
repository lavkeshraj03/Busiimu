"""Product Catalogue owns products, SKU identities and variant attributes."""

from typing import Annotated
from uuid import UUID

from pydantic import Field, StringConstraints, field_validator

from busiimu_platform.business_records import Code, RecordDetails
from busiimu_platform.reference_data import records as reference
from busiimu_platform.tenancy.service import Scope
from busiimu_platform.tenant_http import RecordStamp, TenantBody
from busiimu_platform.tenant_records import Resource, Values, validate_reference


class ProductDetails(RecordDetails):
    description: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
        | None
    ) = None
    unit_id: UUID
    tax_reference_id: UUID | None = None


class NewProduct(ProductDetails):
    code: Code


class Product(NewProduct, RecordStamp):
    pass


Attribute = Annotated[str, StringConstraints(pattern=r"^[A-Za-z][A-Za-z0-9 _-]{0,31}$")]
AttributeValue = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)
]


class VariantDetails(RecordDetails):
    attributes: Annotated[dict[Attribute, AttributeValue], Field(max_length=16)] = Field(
        default_factory=dict,
    )

    @field_validator("attributes")
    @classmethod
    def valid_values(cls, values: dict[str, str]) -> dict[str, str]:
        for value in values.values():
            TenantBody.valid_text(value)
        return values


class NewVariant(VariantDetails):
    product_id: UUID
    sku: Code


class Variant(NewVariant, RecordStamp):
    pass


async def validate_product(current: Scope, values: Values) -> None:
    await validate_reference(reference.units, current, values["unit_id"], values["active"])
    if tax := values["tax_reference_id"]:
        await validate_reference(reference.tax_references, current, tax, values["active"])


products = Resource(
    "catalogue.products",
    "products",
    "catalogue.product",
    NewProduct,
    ProductDetails,
    Product,
    validate=validate_product,
)


async def validate_variant(current: Scope, values: Values) -> None:
    await validate_reference(products, current, values["product_id"], values["active"])


variants = Resource(
    "catalogue.variants",
    "variants",
    "catalogue.variant",
    NewVariant,
    VariantDetails,
    Variant,
    parent_field="product_id",
    validate=validate_variant,
    json_fields=("attributes",),
)
