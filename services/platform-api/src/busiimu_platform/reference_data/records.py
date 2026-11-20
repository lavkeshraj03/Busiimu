"""Organization-scoped reference data owned by the Reference Data domain."""

from typing import Annotated

from pydantic import Field, StringConstraints

from busiimu_platform.business_records import Code, RecordDetails
from busiimu_platform.tenant_http import RecordStamp
from busiimu_platform.tenant_records import Resource


class UnitDetails(RecordDetails):
    symbol: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=24)] | None
    ) = None


class NewUnit(UnitDetails):
    code: Code


class Unit(NewUnit, RecordStamp):
    pass


class NewCurrency(RecordDetails):
    code: Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]
    minor_units: Annotated[int, Field(ge=0, le=9, strict=True)]


class Currency(NewCurrency, RecordStamp):
    pass


class NewTaxReference(RecordDetails):
    code: Code
    jurisdiction: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)
    ]


class TaxReference(NewTaxReference, RecordStamp):
    pass


units = Resource("reference_data.units", "units", "reference_data.unit", NewUnit, UnitDetails, Unit)
currencies = Resource(
    "reference_data.currencies",
    "currencies",
    "reference_data.currency",
    NewCurrency,
    RecordDetails,
    Currency,
)
tax_references = Resource(
    "reference_data.tax_references",
    "tax-references",
    "reference_data.tax_reference",
    NewTaxReference,
    RecordDetails,
    TaxReference,
)
