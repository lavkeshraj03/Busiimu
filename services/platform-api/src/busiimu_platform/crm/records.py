"""CRM owns lead qualification and opportunity outcomes."""

from uuid import UUID

from pydantic import StrictBool

from busiimu_platform.business_records import RecordDetails
from busiimu_platform.contacts.service import select_party
from busiimu_platform.security import require
from busiimu_platform.tenancy.service import Scope
from busiimu_platform.tenant_http import RecordStamp
from busiimu_platform.tenant_records import Resource, Values, validate_reference
from busiimu_platform.workflow import execute


class LeadDetails(RecordDetails):
    qualified: StrictBool = False


class NewLead(LeadDetails):
    party_id: UUID


class Lead(NewLead, RecordStamp):
    pass


class NewOpportunity(RecordDetails):
    lead_id: UUID


class Opportunity(NewOpportunity, RecordStamp):
    won: bool


async def validate_lead(current: Scope, values: Values) -> None:
    party = await select_party(current, values["party_id"])
    require(not values["active"] or party["active"], 409, "Select an active party")


leads = Resource(
    "crm.leads",
    "leads",
    "crm.lead",
    NewLead,
    LeadDetails,
    Lead,
    validate=validate_lead,
)


async def validate_opportunity(current: Scope, values: Values) -> None:
    await validate_reference(leads, current, values["lead_id"], values["active"])
    lead = await leads.get(current, values["lead_id"])
    require(not values["active"] or lead["qualified"], 409, "Qualify the lead first")


opportunities = Resource(
    "crm.opportunities",
    "opportunities",
    "crm.opportunity",
    NewOpportunity,
    RecordDetails,
    Opportunity,
    parent_field="lead_id",
    validate=validate_opportunity,
)


async def open_customer(current: Scope, opportunity_id: UUID, customer_id: UUID) -> Values:
    opportunity = await opportunities.get(current, opportunity_id)
    require(opportunity["active"] and not opportunity["won"], 409, "Opportunity is closed")
    lead = await leads.get(current, opportunity["lead_id"])
    require(lead["active"] and lead["qualified"], 409, "An active qualified lead is required")
    require(lead["party_id"] == customer_id, 409, "Customer must match the lead's party")
    customer = await select_party(current, customer_id)
    require(customer["active"] and customer["is_customer"], 409, "Select an active customer")
    return customer


async def mark_won(current: Scope, opportunity_id: UUID) -> None:
    await execute(
        current,
        """UPDATE crm.opportunities SET won=true,version=version+1
        WHERE tenant_id=:tenant AND id=:id""",
        id=opportunity_id,
    )
