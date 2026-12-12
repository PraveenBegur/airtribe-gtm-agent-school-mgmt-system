from pydantic import BaseModel, ConfigDict, Field
from datetime import datetime
from typing import Any


class EnquiryRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    email: str = Field(max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    phone: str = Field(max_length=32, pattern=r"^\+?[0-9(). -]*[0-9][0-9(). -]*$")
    requirements: str = Field(min_length=1, max_length=50)


class RunRequest(BaseModel):
    city: str
    state: str
    board: str = "CBSE"
    school_type: str = "PRIVATE"
    target_count: int = 100
    campaign_id: str | None = None


class RunResponse(BaseModel):
    run_id: str
    status: str
    schools_discovered: int
    schools_enriched: int
    leads_qualified: int
    high_priority: int


class LeadListItem(BaseModel):
    lead_id: str
    school_name: str
    city: str
    board: str
    score: float | None
    priority: str | None
    status: str


class LeadDetail(BaseModel):
    lead_id: str
    school_name: str
    city: str
    state: str
    board: str
    school_type: str
    website: str | None
    student_strength: int | None
    contacts: list[dict]
    score: float | None
    priority: str | None
    explanation: str | None
    status: str


class ApprovalAction(BaseModel):
    action: str  # "approve" or "reject"
    reviewer: str
    note: str | None = None


class StatsResponse(BaseModel):
    schools_total: int
    leads_total: int
    leads_high: int
    leads_medium: int
    leads_low: int
    outreach_pending_approval: int
    demos_scheduled: int
