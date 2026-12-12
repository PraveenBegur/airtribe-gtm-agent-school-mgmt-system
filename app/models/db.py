"""
All ORM models for the School GTM Agent.
Every table uses UUID primary keys and UTC timestamps.
"""
import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------

class BoardType(str, enum.Enum):
    CBSE = "CBSE"
    ICSE = "ICSE"
    STATE = "STATE"
    IB = "IB"
    CAMBRIDGE = "CAMBRIDGE"
    OTHER = "OTHER"


class SchoolType(str, enum.Enum):
    PRIVATE = "PRIVATE"
    GOVERNMENT = "GOVERNMENT"
    AIDED = "AIDED"
    INTERNATIONAL = "INTERNATIONAL"


class LeadStatus(str, enum.Enum):
    NEW = "NEW"
    ENRICHED = "ENRICHED"
    QUALIFIED = "QUALIFIED"
    IN_OUTREACH = "IN_OUTREACH"
    DEMO_SCHEDULED = "DEMO_SCHEDULED"
    OPPORTUNITY = "OPPORTUNITY"
    CLOSED_WON = "CLOSED_WON"
    CLOSED_LOST = "CLOSED_LOST"
    DISQUALIFIED = "DISQUALIFIED"


class LeadPriority(str, enum.Enum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


class OutreachStatus(str, enum.Enum):
    DRAFT = "DRAFT"
    PENDING_APPROVAL = "PENDING_APPROVAL"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    SENT = "SENT"
    BOUNCED = "BOUNCED"
    REPLIED = "REPLIED"


class ApprovalStatus(str, enum.Enum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class AgentRunStatus(str, enum.Enum):
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    INTERRUPTED = "INTERRUPTED"


# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------

def _uuid() -> str:
    return str(uuid.uuid4())


def _now() -> datetime:
    return datetime.utcnow()


# ---------------------------------------------------------------------------
# 1. schools
# ---------------------------------------------------------------------------

class School(Base):
    __tablename__ = "schools"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    city: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    state: Mapped[str] = mapped_column(String(100), nullable=False)
    district: Mapped[str | None] = mapped_column(String(100))
    address: Mapped[str | None] = mapped_column(Text)
    pincode: Mapped[str | None] = mapped_column(String(10))
    board: Mapped[BoardType] = mapped_column(Enum(BoardType), nullable=False)
    school_type: Mapped[SchoolType] = mapped_column(Enum(SchoolType), nullable=False)
    website: Mapped[str | None] = mapped_column(String(500))
    student_strength: Mapped[int | None] = mapped_column(Integer)
    branch_count: Mapped[int | None] = mapped_column(Integer)
    affiliation_number: Mapped[str | None] = mapped_column(String(50))
    udise_code: Mapped[str | None] = mapped_column(String(20))
    source_url: Mapped[str | None] = mapped_column(String(1000))
    source_name: Mapped[str | None] = mapped_column(String(100))
    extra_data: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)

    contacts: Mapped[list["SchoolContact"]] = relationship(back_populates="school")
    lead: Mapped["Lead | None"] = relationship(back_populates="school", uselist=False)


# ---------------------------------------------------------------------------
# 2. school_contacts
# ---------------------------------------------------------------------------

class SchoolContact(Base):
    __tablename__ = "school_contacts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    school_id: Mapped[str] = mapped_column(ForeignKey("schools.id"), nullable=False, index=True)
    name: Mapped[str | None] = mapped_column(String(255))
    role: Mapped[str | None] = mapped_column(String(100))  # Principal, Owner, Correspondent
    email: Mapped[str | None] = mapped_column(String(255))
    phone: Mapped[str | None] = mapped_column(String(30))
    email_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    phone_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    source_url: Mapped[str | None] = mapped_column(String(1000))
    collected_at: Mapped[datetime] = mapped_column(DateTime, default=_now)

    school: Mapped["School"] = relationship(back_populates="contacts")


# ---------------------------------------------------------------------------
# 3. leads
# ---------------------------------------------------------------------------

class Lead(Base):
    __tablename__ = "leads"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    school_id: Mapped[str] = mapped_column(ForeignKey("schools.id"), unique=True, nullable=False)
    status: Mapped[LeadStatus] = mapped_column(Enum(LeadStatus), default=LeadStatus.NEW, index=True)
    priority: Mapped[LeadPriority | None] = mapped_column(Enum(LeadPriority), index=True)
    owner: Mapped[str | None] = mapped_column(String(255))
    campaign_id: Mapped[str | None] = mapped_column(ForeignKey("campaigns.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)

    school: Mapped["School"] = relationship(back_populates="lead")
    score: Mapped["LeadScore | None"] = relationship(back_populates="lead", uselist=False)
    messages: Mapped[list["OutreachMessage"]] = relationship(back_populates="lead")
    activities: Mapped[list["Activity"]] = relationship(back_populates="lead")
    meetings: Mapped[list["Meeting"]] = relationship(back_populates="lead")
    opportunity: Mapped["Opportunity | None"] = relationship(back_populates="lead", uselist=False)


# ---------------------------------------------------------------------------
# 4. lead_scores
# ---------------------------------------------------------------------------

class LeadScore(Base):
    __tablename__ = "lead_scores"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    lead_id: Mapped[str] = mapped_column(ForeignKey("leads.id"), unique=True, nullable=False)
    total_score: Mapped[float] = mapped_column(Float, nullable=False)
    size_score: Mapped[float | None] = mapped_column(Float)
    type_score: Mapped[float | None] = mapped_column(Float)
    tech_score: Mapped[float | None] = mapped_column(Float)
    intent_score: Mapped[float | None] = mapped_column(Float)
    contact_score: Mapped[float | None] = mapped_column(Float)
    explanation: Mapped[str | None] = mapped_column(Text)
    scored_at: Mapped[datetime] = mapped_column(DateTime, default=_now)

    lead: Mapped["Lead"] = relationship(back_populates="score")


# ---------------------------------------------------------------------------
# 5. campaigns
# ---------------------------------------------------------------------------

class Campaign(Base):
    __tablename__ = "campaigns"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    target_city: Mapped[str | None] = mapped_column(String(100))
    target_board: Mapped[str | None] = mapped_column(String(50))
    target_school_type: Mapped[str | None] = mapped_column(String(50))
    target_min_students: Mapped[int | None] = mapped_column(Integer)
    target_max_students: Mapped[int | None] = mapped_column(Integer)
    target_count: Mapped[int | None] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


# ---------------------------------------------------------------------------
# 6. outreach_messages
# ---------------------------------------------------------------------------

class OutreachMessage(Base):
    __tablename__ = "outreach_messages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    lead_id: Mapped[str] = mapped_column(ForeignKey("leads.id"), nullable=False, index=True)
    channel: Mapped[str] = mapped_column(String(30))  # email, whatsapp, sms
    subject: Mapped[str | None] = mapped_column(String(500))
    body: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[OutreachStatus] = mapped_column(Enum(OutreachStatus), default=OutreachStatus.DRAFT)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)

    lead: Mapped["Lead"] = relationship(back_populates="messages")
    approval: Mapped["Approval | None"] = relationship(back_populates="message", uselist=False)


# ---------------------------------------------------------------------------
# 7. activities
# ---------------------------------------------------------------------------

class Activity(Base):
    __tablename__ = "activities"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    lead_id: Mapped[str] = mapped_column(ForeignKey("leads.id"), nullable=False, index=True)
    activity_type: Mapped[str] = mapped_column(String(50))  # call, reply, follow_up, note
    description: Mapped[str | None] = mapped_column(Text)
    performed_by: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)

    lead: Mapped["Lead"] = relationship(back_populates="activities")


# ---------------------------------------------------------------------------
# 8. meetings
# ---------------------------------------------------------------------------

class Meeting(Base):
    __tablename__ = "meetings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    lead_id: Mapped[str] = mapped_column(ForeignKey("leads.id"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    scheduled_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    duration_minutes: Mapped[int] = mapped_column(Integer, default=30)
    calendar_event_id: Mapped[str | None] = mapped_column(String(255))
    meet_link: Mapped[str | None] = mapped_column(String(500))
    confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)

    lead: Mapped["Lead"] = relationship(back_populates="meetings")


# ---------------------------------------------------------------------------
# 9. opportunities
# ---------------------------------------------------------------------------

class Opportunity(Base):
    __tablename__ = "opportunities"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    lead_id: Mapped[str] = mapped_column(ForeignKey("leads.id"), unique=True, nullable=False)
    stage: Mapped[str] = mapped_column(String(50), default="DISCOVERY")
    expected_value_inr: Mapped[float | None] = mapped_column(Float)
    expected_close_date: Mapped[datetime | None] = mapped_column(DateTime)
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)

    lead: Mapped["Lead"] = relationship(back_populates="opportunity")


# ---------------------------------------------------------------------------
# 10. approvals
# ---------------------------------------------------------------------------

class Approval(Base):
    __tablename__ = "approvals"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    message_id: Mapped[str] = mapped_column(ForeignKey("outreach_messages.id"), unique=True, nullable=False)
    status: Mapped[ApprovalStatus] = mapped_column(Enum(ApprovalStatus), default=ApprovalStatus.PENDING)
    reviewer: Mapped[str | None] = mapped_column(String(255))
    reviewer_note: Mapped[str | None] = mapped_column(Text)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)

    message: Mapped["OutreachMessage"] = relationship(back_populates="approval")


# ---------------------------------------------------------------------------
# 11. suppression_list
# ---------------------------------------------------------------------------

class SuppressionEntry(Base):
    __tablename__ = "suppression_list"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    email: Mapped[str | None] = mapped_column(String(255), unique=True, index=True)
    phone: Mapped[str | None] = mapped_column(String(30), unique=True)
    school_id: Mapped[str | None] = mapped_column(ForeignKey("schools.id"))
    reason: Mapped[str | None] = mapped_column(String(255))  # opted_out, bounced, do_not_contact
    added_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


# ---------------------------------------------------------------------------
# 12. agent_runs
# ---------------------------------------------------------------------------

class AgentRun(Base):
    __tablename__ = "agent_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    campaign_id: Mapped[str | None] = mapped_column(ForeignKey("campaigns.id"))
    trigger: Mapped[str | None] = mapped_column(String(100))  # api, scheduled, manual
    status: Mapped[AgentRunStatus] = mapped_column(Enum(AgentRunStatus), default=AgentRunStatus.RUNNING)
    input_params: Mapped[dict | None] = mapped_column(JSONB)
    result_summary: Mapped[dict | None] = mapped_column(JSONB)
    error_message: Mapped[str | None] = mapped_column(Text)
    schools_discovered: Mapped[int] = mapped_column(Integer, default=0)
    schools_enriched: Mapped[int] = mapped_column(Integer, default=0)
    leads_qualified: Mapped[int] = mapped_column(Integer, default=0)
    started_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)


class Enquiry(Base):
    __tablename__ = "enquiries"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    first_name: Mapped[str] = mapped_column(String(100))
    last_name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(254))
    phone: Mapped[str] = mapped_column(String(32))
    requirements: Mapped[str] = mapped_column(String(50))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
