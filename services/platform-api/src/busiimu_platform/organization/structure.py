"""Organization-owned legal companies and their branches."""

from uuid import UUID

from busiimu_platform.business_records import Code, RecordDetails
from busiimu_platform.tenancy.service import Scope
from busiimu_platform.tenant_http import RecordStamp
from busiimu_platform.tenant_records import Resource, Values, validate_reference


class NewCompany(RecordDetails):
    code: Code


class Company(NewCompany, RecordStamp):
    pass


class NewBranch(RecordDetails):
    code: Code
    company_id: UUID


class Branch(NewBranch, RecordStamp):
    pass


companies = Resource(
    "organization.companies",
    "companies",
    "organization.company",
    NewCompany,
    RecordDetails,
    Company,
)


async def validate_company(current: Scope, values: Values) -> None:
    await validate_reference(companies, current, values["company_id"], values["active"])


branches = Resource(
    "organization.branches",
    "branches",
    "organization.branch",
    NewBranch,
    RecordDetails,
    Branch,
    parent_field="company_id",
    validate=validate_company,
)
