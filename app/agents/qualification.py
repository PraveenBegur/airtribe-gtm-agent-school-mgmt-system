"""
Lead Qualification Agent.

Scores each school 0–100 using a weighted model:
  - School size (500–2000 students ideal)   25%
  - School type (private preferred)          20%
  - Technology requirements evidence         20%
  - Buying intent signals                    20%
  - Contact availability                     15%

Python handles the weighted arithmetic; the LLM interprets qualitative
signals and writes the human-readable explanation.
"""
import logging
from dataclasses import dataclass

from langchain_openai import ChatOpenAI
from langchain.schema import HumanMessage, SystemMessage
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.db import Lead, LeadPriority, LeadScore, LeadStatus, School, SchoolContact, SchoolType

logger = logging.getLogger(__name__)

llm = ChatOpenAI(model="gpt-4o-mini", temperature=0, openai_api_key=settings.openai_api_key)

# ICP configuration — adjust to match your product's sweet spot
ICP = {
    "min_students": 500,
    "ideal_min_students": 700,
    "ideal_max_students": 2000,
    "max_students": 3000,
    "preferred_school_type": SchoolType.PRIVATE,
}

WEIGHTS = {
    "size": 0.25,
    "school_type": 0.20,
    "tech_requirements": 0.20,
    "buying_intent": 0.20,
    "contact_availability": 0.15,
}


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

@dataclass
class QualificationResult:
    lead_id: str
    total_score: float
    priority: LeadPriority
    explanation: str


async def run_qualification(school: School, db: AsyncSession) -> QualificationResult:
    # Fetch contacts for this school
    stmt = select(SchoolContact).where(SchoolContact.school_id == school.id)
    contacts = (await db.execute(stmt)).scalars().all()

    # --- Component scores (0–100 each) ---
    size_score = _score_size(school)
    type_score = _score_school_type(school)
    contact_score = _score_contact_availability(contacts)

    # LLM-interpreted scores
    tech_score, intent_score, explanation = await _llm_score(school, contacts)

    # Weighted total
    total = (
        size_score * WEIGHTS["size"]
        + type_score * WEIGHTS["school_type"]
        + tech_score * WEIGHTS["tech_requirements"]
        + intent_score * WEIGHTS["buying_intent"]
        + contact_score * WEIGHTS["contact_availability"]
    )
    total = round(min(max(total, 0), 100), 1)

    priority = _to_priority(total)

    # Persist lead + score
    lead = await _upsert_lead(school, priority, db)
    await _save_score(
        lead_id=lead.id,
        total=total,
        size=size_score,
        school_type=type_score,
        tech=tech_score,
        intent=intent_score,
        contact=contact_score,
        explanation=explanation,
        db=db,
    )

    return QualificationResult(
        lead_id=lead.id,
        total_score=total,
        priority=priority,
        explanation=explanation,
    )


# ---------------------------------------------------------------------------
# Component scoring
# ---------------------------------------------------------------------------

def _score_size(school: School) -> float:
    s = school.student_strength
    if s is None:
        return 40.0  # unknown — give partial credit, enrichment may fill later

    if ICP["ideal_min_students"] <= s <= ICP["ideal_max_students"]:
        return 100.0
    if ICP["min_students"] <= s < ICP["ideal_min_students"]:
        # Linear scale from 50→100
        return 50.0 + 50.0 * (s - ICP["min_students"]) / (ICP["ideal_min_students"] - ICP["min_students"])
    if ICP["ideal_max_students"] < s <= ICP["max_students"]:
        return 80.0  # larger schools still worth pursuing
    if s > ICP["max_students"]:
        return 60.0  # enterprise — longer cycle
    return 20.0  # too small


def _score_school_type(school: School) -> float:
    if school.school_type == ICP["preferred_school_type"]:
        return 100.0
    if school.school_type == SchoolType.INTERNATIONAL:
        return 80.0
    if school.school_type == SchoolType.AIDED:
        return 50.0
    return 20.0  # government schools — not target for SaaS


def _score_contact_availability(contacts: list[SchoolContact]) -> float:
    if not contacts:
        return 0.0
    has_email = any(c.email for c in contacts)
    has_phone = any(c.phone for c in contacts)
    has_decision_maker = any(
        c.role and any(r in (c.role or "").lower() for r in ["principal", "owner", "correspondent", "director"])
        for c in contacts
    )
    score = 0.0
    if has_email:
        score += 50.0
    if has_phone:
        score += 30.0
    if has_decision_maker:
        score += 20.0
    return min(score, 100.0)


async def _llm_score(
    school: School,
    contacts: list[SchoolContact],
) -> tuple[float, float, str]:
    """Returns (tech_score, intent_score, explanation)."""

    contact_summary = ", ".join(
        f"{c.name or 'unknown'} ({c.role or 'unknown role'})"
        for c in contacts[:3]
    ) or "No contacts found"

    prompt = f"""
You are evaluating whether this school is a good fit for a School ERP SaaS product.

Product: Complete School ERP for Indian private schools.
Key features: Fee management, attendance, parent communication, admissions, exams, payroll, transport, mobile app.
Pricing: Annual subscription. Deployment: Cloud SaaS.
Ideal customer: Private school, 500–2000 students.

School details:
- Name: {school.name}
- City: {school.city}, {school.state}
- Board: {school.board.value if school.board else "unknown"}
- Type: {school.school_type.value if school.school_type else "unknown"}
- Students: {school.student_strength or "unknown"}
- Website: {school.website or "none"}
- Contacts: {contact_summary}
- Extra data: {school.extra_data or {}}

Evaluate two factors (each 0–100):
1. Technology Requirements: Does this school likely need an ERP? Consider size, board, type.
2. Buying Intent: Any signals they are actively looking, recently opened, growing, or have pain points?

Respond as JSON:
{{
  "tech_score": <0-100>,
  "intent_score": <0-100>,
  "explanation": "<2–3 sentence plain-English summary of why this school is or isn't a good fit>"
}}
"""
    try:
        response = await llm.ainvoke([
            SystemMessage(content="You are a B2B SaaS sales qualification analyst. Return only valid JSON."),
            HumanMessage(content=prompt),
        ])
        import json
        data = json.loads(response.content.strip().lstrip("```json").rstrip("```"))
        return (
            float(data.get("tech_score", 50)),
            float(data.get("intent_score", 50)),
            data.get("explanation", ""),
        )
    except Exception as exc:
        logger.warning("LLM qualification failed for %s: %s", school.name, exc)
        return 50.0, 50.0, "Qualification scoring unavailable — defaulting to 50."


# ---------------------------------------------------------------------------
# Routing
# ---------------------------------------------------------------------------

def _to_priority(score: float) -> LeadPriority:
    if score >= 80:
        return LeadPriority.HIGH
    if score >= 60:
        return LeadPriority.MEDIUM
    return LeadPriority.LOW


# ---------------------------------------------------------------------------
# Database helpers
# ---------------------------------------------------------------------------

async def _upsert_lead(school: School, priority: LeadPriority, db: AsyncSession) -> Lead:
    stmt = select(Lead).where(Lead.school_id == school.id)
    lead = (await db.execute(stmt)).scalar_one_or_none()
    if lead is None:
        lead = Lead(school_id=school.id, status=LeadStatus.QUALIFIED, priority=priority)
        db.add(lead)
    else:
        lead.status = LeadStatus.QUALIFIED
        lead.priority = priority
    await db.commit()
    await db.refresh(lead)
    return lead


async def _save_score(
    lead_id: str,
    total: float,
    size: float,
    school_type: float,
    tech: float,
    intent: float,
    contact: float,
    explanation: str,
    db: AsyncSession,
) -> None:
    stmt = select(LeadScore).where(LeadScore.lead_id == lead_id)
    score_row = (await db.execute(stmt)).scalar_one_or_none()
    if score_row is None:
        score_row = LeadScore(lead_id=lead_id)
        db.add(score_row)

    score_row.total_score = total
    score_row.size_score = size
    score_row.type_score = school_type
    score_row.tech_score = tech
    score_row.intent_score = intent
    score_row.contact_score = contact
    score_row.explanation = explanation
    await db.commit()
