"""Read-only commercial analysis for the configured synthetic tenant."""

from datetime import date
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Request

from busiimu_platform.analytics import gemini
from busiimu_platform.analytics.routes import CommercialDailyReport, read_commercial_daily
from busiimu_platform.audit import service as audit
from busiimu_platform.identity import service as identity
from busiimu_platform.identity.routes import Body
from busiimu_platform.security import require
from busiimu_platform.tenant_http import Reader, Svc, Writer
from busiimu_platform.workflow import authorized

router = APIRouter(prefix="/api/v1/organizations/{organization_id}/analytics", tags=["analytics"])
QUESTIONS = {
    "overview": "Summarize shipment and invoice posting activity for the selected dates.",
    "shipments": "Summarize how the daily number of shipped orders changed.",
    "invoices": "Summarize how the daily number of posted invoices changed.",
}
INSTRUCTION = (
    "Explain the supplied synthetic commercial report in plain text. "
    "Use only the supplied UTC dates and counts. A zero count means no projected events; "
    "it does not establish that there was no business activity. "
    "The projection can lag. State when the evidence is insufficient. "
    "Do not invent causes, financial amounts or operational advice. Use at most 150 words."
)


class AnalystAvailability(Body):
    available: bool


class AnalystQuery(Body):
    from_date: date
    to_date: date
    question: Literal["overview", "shipments", "invoices"]


class AnalystAnswer(Body):
    id: UUID
    model: str
    answer: str
    source: CommercialDailyReport


@router.get("/analyst")
async def availability(organization_id: UUID, svc: Svc, user: Reader) -> AnalystAvailability:
    async with authorized(svc, user, organization_id, "events.read"):
        return AnalystAvailability(
            available=svc.settings.gemini_demo_enabled
            and svc.settings.gemini_demo_tenant_id == organization_id
        )


@router.post("/analyst")
async def answer(
    organization_id: UUID, body: AnalystQuery, request: Request, svc: Svc, user: Writer
) -> AnalystAnswer:
    settings = svc.settings
    run_id = uuid4()
    async with authorized(svc, user, organization_id, "events.read") as current:
        require(settings.gemini_demo_tenant_id == organization_id, 404, "Resource not found")
        key = settings.gemini_api_key
        require(settings.gemini_demo_enabled, 503, "Gemini demo is unavailable")
        assert key is not None
        source = await read_commercial_daily(current, body.from_date, body.to_date)
        await svc.rate("analyst.actor", str(user.user_id), 3, 60)
        await svc.rate("analyst.demo_minute", str(organization_id), 5, 60)
        await svc.rate("analyst.demo_day", str(organization_id), 25, 86400)
        await audit.append(
            current.connection,
            user,
            request.state.request_id,
            "analytics.analyst.requested",
            run_id,
            organization_id,
        )

    failure = None
    result = ""
    report_json = source.model_dump_json(exclude={"last_projected_at"})
    try:
        result = await gemini.generate(
            key,
            INSTRUCTION,
            f"{QUESTIONS[body.question]}\n\nReport (JSON):\n{report_json}",
        )
    except gemini.GeminiQuotaExceeded:
        failure = HTTPException(429, "Gemini quota is temporarily exhausted")
    except gemini.GeminiUnavailable:
        failure = HTTPException(503, "Gemini is temporarily unavailable")

    latest = await identity.current(svc, request)
    require(latest is not None and latest.session_id == user.session_id, 401, "Session revoked")
    assert latest is not None
    async with authorized(svc, latest, organization_id, "events.read") as current:
        await audit.append(
            current.connection,
            latest,
            request.state.request_id,
            "analytics.analyst.completed",
            run_id,
            organization_id,
            outcome="denied" if failure else "success",
        )
    if failure is not None:
        raise failure
    return AnalystAnswer(id=run_id, model=gemini.MODEL, answer=result, source=source)
