import asyncio
import logging
from pathlib import Path

from fastapi import FastAPI, HTTPException, Depends
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.orchestrator import run_gtm_pipeline
from app.core.database import get_db
from app.models.db import (
    AgentRun, Approval, ApprovalStatus, Enquiry, Lead, LeadPriority,
    LeadScore, Meeting, OutreachMessage, OutreachStatus, School, SchoolContact,
)
from app.schemas.gtm import (
    ApprovalAction, EnquiryRequest, LeadDetail, LeadListItem, RunRequest, RunResponse, StatsResponse,
)

logger = logging.getLogger(__name__)

app = FastAPI(title="School GTM Agent API", version="0.1.0")

web_directory = Path(__file__).resolve().parents[1] / "web"
app.mount("/web", StaticFiles(directory=web_directory), name="web")


@app.get("/", include_in_schema=False)
async def home():
    return FileResponse(web_directory / "index.html")


@app.post("/enquiries", status_code=201)
async def create_enquiry(req: EnquiryRequest, db: AsyncSession = Depends(get_db)):
    db.add(Enquiry(**req.model_dump()))
    await db.commit()
    return {"status": "received"}


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------

@app.get("/health")
async def health():
    return {"status": "ok"}


# ---------------------------------------------------------------------------
# Runs — trigger the pipeline
# ---------------------------------------------------------------------------

@app.post("/runs", response_model=RunResponse, status_code=202)
async def trigger_run(req: RunRequest):
    """
    Starts the Discovery → Enrichment → Qualification pipeline.
    Runs asynchronously; returns a summary when complete.
    """
    final_state = await run_gtm_pipeline(
        city=req.city,
        state=req.state,
        board=req.board,
        school_type=req.school_type,
        target_count=req.target_count,
        campaign_id=req.campaign_id,
    )

    async with __import__("app.core.database", fromlist=["AsyncSessionLocal"]).AsyncSessionLocal() as db:
        stmt = select(AgentRun).where(AgentRun.id == final_state.agent_run_id)
        run = (await db.execute(stmt)).scalar_one_or_none()

    return RunResponse(
        run_id=final_state.agent_run_id or "",
        status=run.status.value if run else "COMPLETED",
        schools_discovered=final_state.total_discovered,
        schools_enriched=final_state.total_enriched,
        leads_qualified=final_state.total_qualified,
        high_priority=final_state.total_high_priority,
    )


# ---------------------------------------------------------------------------
# Leads
# ---------------------------------------------------------------------------

@app.get("/leads", response_model=list[LeadListItem])
async def list_leads(
    priority: str | None = None,
    status: str | None = None,
    city: str | None = None,
    limit: int = 50,
    offset: int = 0,
    db: AsyncSession = Depends(get_db),
):
    stmt = (
        select(Lead, School, LeadScore)
        .join(School, Lead.school_id == School.id)
        .outerjoin(LeadScore, LeadScore.lead_id == Lead.id)
    )
    if priority:
        stmt = stmt.where(Lead.priority == priority.upper())
    if status:
        stmt = stmt.where(Lead.status == status.upper())
    if city:
        stmt = stmt.where(School.city.ilike(f"%{city}%"))

    stmt = stmt.order_by(LeadScore.total_score.desc().nullslast()).limit(limit).offset(offset)
    rows = (await db.execute(stmt)).all()

    return [
        LeadListItem(
            lead_id=lead.id,
            school_name=school.name,
            city=school.city,
            board=school.board.value,
            score=score.total_score if score else None,
            priority=lead.priority.value if lead.priority else None,
            status=lead.status.value,
        )
        for lead, school, score in rows
    ]


@app.get("/leads/{lead_id}", response_model=LeadDetail)
async def get_lead(lead_id: str, db: AsyncSession = Depends(get_db)):
    lead = await db.get(Lead, lead_id)
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    school = await db.get(School, lead.school_id)

    stmt = select(SchoolContact).where(SchoolContact.school_id == school.id)
    contacts = (await db.execute(stmt)).scalars().all()

    stmt2 = select(LeadScore).where(LeadScore.lead_id == lead_id)
    score_row = (await db.execute(stmt2)).scalar_one_or_none()

    return LeadDetail(
        lead_id=lead.id,
        school_name=school.name,
        city=school.city,
        state=school.state,
        board=school.board.value,
        school_type=school.school_type.value,
        website=school.website,
        student_strength=school.student_strength,
        contacts=[
            {"name": c.name, "role": c.role, "email": c.email, "phone": c.phone}
            for c in contacts
        ],
        score=score_row.total_score if score_row else None,
        priority=lead.priority.value if lead.priority else None,
        explanation=score_row.explanation if score_row else None,
        status=lead.status.value,
    )


# ---------------------------------------------------------------------------
# Approvals
# ---------------------------------------------------------------------------

@app.patch("/approvals/{approval_id}")
async def review_approval(
    approval_id: str,
    action: ApprovalAction,
    db: AsyncSession = Depends(get_db),
):
    approval = await db.get(Approval, approval_id)
    if not approval:
        raise HTTPException(status_code=404, detail="Approval not found")

    from datetime import datetime
    if action.action == "approve":
        approval.status = ApprovalStatus.APPROVED
        # Mark the message as approved
        msg = await db.get(OutreachMessage, approval.message_id)
        if msg:
            msg.status = OutreachStatus.APPROVED
    elif action.action == "reject":
        approval.status = ApprovalStatus.REJECTED
        msg = await db.get(OutreachMessage, approval.message_id)
        if msg:
            msg.status = OutreachStatus.REJECTED
    else:
        raise HTTPException(status_code=400, detail="action must be 'approve' or 'reject'")

    approval.reviewer = action.reviewer
    approval.reviewer_note = action.note
    approval.reviewed_at = datetime.utcnow()
    await db.commit()
    return {"status": "updated", "approval_id": approval_id}


# ---------------------------------------------------------------------------
# Stats dashboard endpoint
# ---------------------------------------------------------------------------

@app.get("/stats", response_model=StatsResponse)
async def get_stats(db: AsyncSession = Depends(get_db)):
    schools_total = (await db.execute(select(func.count()).select_from(School))).scalar()
    leads_total = (await db.execute(select(func.count()).select_from(Lead))).scalar()
    leads_high = (await db.execute(
        select(func.count()).select_from(Lead).where(Lead.priority == LeadPriority.HIGH)
    )).scalar()
    leads_medium = (await db.execute(
        select(func.count()).select_from(Lead).where(Lead.priority == LeadPriority.MEDIUM)
    )).scalar()
    leads_low = (await db.execute(
        select(func.count()).select_from(Lead).where(Lead.priority == LeadPriority.LOW)
    )).scalar()
    pending_approval = (await db.execute(
        select(func.count()).select_from(Approval).where(Approval.status == ApprovalStatus.PENDING)
    )).scalar()
    demos = (await db.execute(select(func.count()).select_from(Meeting))).scalar()

    return StatsResponse(
        schools_total=schools_total or 0,
        leads_total=leads_total or 0,
        leads_high=leads_high or 0,
        leads_medium=leads_medium or 0,
        leads_low=leads_low or 0,
        outreach_pending_approval=pending_approval or 0,
        demos_scheduled=demos or 0,
    )
