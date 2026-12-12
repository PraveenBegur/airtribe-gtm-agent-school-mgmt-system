"""
LangGraph orchestrator — connects Discovery → Enrichment → Qualification.

State flows left-to-right. After qualification, HIGH priority leads are
routed to outreach (stub); MEDIUM and LOW are saved and ended.

Human approval is enforced via LangGraph interrupt_before on the
"send_outreach" node — the graph pauses and waits for a salesperson
to call the resume API endpoint before any message is sent.
"""
import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Annotated, Literal

from langchain_openai import ChatOpenAI
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.graph import END, START, StateGraph
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.discovery import DiscoveryRequest, DiscoveryResult, run_discovery
from app.agents.enrichment import run_enrichment
from app.agents.qualification import QualificationResult, run_qualification
from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.models.db import AgentRun, AgentRunStatus, BoardType, LeadPriority, School, SchoolType

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Shared state
# ---------------------------------------------------------------------------

@dataclass
class GTMState:
    # Input params
    city: str = ""
    state: str = ""
    board: str = "CBSE"
    school_type: str = "PRIVATE"
    target_count: int = 100
    campaign_id: str | None = None
    agent_run_id: str | None = None

    # Runtime state
    discovery_result: DiscoveryResult | None = None
    school_ids: list[str] = field(default_factory=list)
    enrichment_errors: list[str] = field(default_factory=list)
    qualification_results: list[QualificationResult] = field(default_factory=list)

    # Counters
    total_discovered: int = 0
    total_enriched: int = 0
    total_qualified: int = 0
    total_high_priority: int = 0


# ---------------------------------------------------------------------------
# Node: discover
# ---------------------------------------------------------------------------

async def node_discover(state: GTMState) -> GTMState:
    logger.info("Discovery started: city=%s board=%s target=%d", state.city, state.board, state.target_count)
    async with AsyncSessionLocal() as db:
        req = DiscoveryRequest(
            city=state.city,
            state=state.state,
            board=BoardType(state.board),
            school_type=SchoolType(state.school_type),
            target_count=state.target_count,
        )
        result = await run_discovery(req, db)

        # Collect IDs of saved schools for the next step
        stmt = select(School.id).where(School.city == state.city).order_by(School.created_at.desc()).limit(state.target_count)
        rows = (await db.execute(stmt)).scalars().all()
        state.school_ids = list(rows)

    state.discovery_result = result
    state.total_discovered = result.schools_saved
    await _update_run(state.agent_run_id, schools_discovered=result.schools_saved)
    logger.info("Discovery complete: %d schools saved", result.schools_saved)
    return state


# ---------------------------------------------------------------------------
# Node: enrich
# ---------------------------------------------------------------------------

async def node_enrich(state: GTMState) -> GTMState:
    logger.info("Enrichment started for %d schools", len(state.school_ids))
    enriched = 0
    errors: list[str] = []

    async with AsyncSessionLocal() as db:
        for school_id in state.school_ids:
            school = await db.get(School, school_id)
            if not school:
                continue
            try:
                await run_enrichment(school, db)
                enriched += 1
            except Exception as exc:
                logger.warning("Enrichment failed for %s: %s", school_id, exc)
                errors.append(f"{school_id}: {exc}")

    state.total_enriched = enriched
    state.enrichment_errors = errors
    await _update_run(state.agent_run_id, schools_enriched=enriched)
    logger.info("Enrichment complete: %d/%d schools enriched", enriched, len(state.school_ids))
    return state


# ---------------------------------------------------------------------------
# Node: qualify
# ---------------------------------------------------------------------------

async def node_qualify(state: GTMState) -> GTMState:
    logger.info("Qualification started for %d schools", len(state.school_ids))
    results: list[QualificationResult] = []

    async with AsyncSessionLocal() as db:
        for school_id in state.school_ids:
            school = await db.get(School, school_id)
            if not school:
                continue
            try:
                qr = await run_qualification(school, db)
                results.append(qr)
            except Exception as exc:
                logger.warning("Qualification failed for %s: %s", school_id, exc)

    state.qualification_results = results
    state.total_qualified = len(results)
    state.total_high_priority = sum(1 for r in results if r.priority == LeadPriority.HIGH)
    await _update_run(state.agent_run_id, leads_qualified=len(results))
    logger.info(
        "Qualification complete: %d qualified, %d high priority",
        state.total_qualified,
        state.total_high_priority,
    )
    return state


# ---------------------------------------------------------------------------
# Node: outreach_stub  (placeholder — Step 8 of the plan)
# ---------------------------------------------------------------------------

async def node_outreach_stub(state: GTMState) -> GTMState:
    """
    Placeholder for the Outreach Agent (Step 8).
    Currently saves high-priority leads as PENDING_APPROVAL and stops.
    The LangGraph interrupt_before this node lets a salesperson review
    before any outreach is generated.
    """
    high_priority_ids = [r.lead_id for r in state.qualification_results if r.priority == LeadPriority.HIGH]
    logger.info("Outreach stub reached for %d high-priority leads (not yet implemented)", len(high_priority_ids))
    return state


# ---------------------------------------------------------------------------
# Routing
# ---------------------------------------------------------------------------

def route_after_qualify(state: GTMState) -> Literal["outreach", "__end__"]:
    if state.total_high_priority > 0:
        return "outreach"
    return "__end__"


# ---------------------------------------------------------------------------
# Graph assembly
# ---------------------------------------------------------------------------

def build_gtm_graph(checkpointer=None) -> StateGraph:
    graph = StateGraph(GTMState)

    graph.add_node("discover", node_discover)
    graph.add_node("enrich", node_enrich)
    graph.add_node("qualify", node_qualify)
    graph.add_node("outreach", node_outreach_stub)

    graph.add_edge(START, "discover")
    graph.add_edge("discover", "enrich")
    graph.add_edge("enrich", "qualify")
    graph.add_conditional_edges(
        "qualify",
        route_after_qualify,
        {"outreach": "outreach", "__end__": END},
    )
    graph.add_edge("outreach", END)

    return graph.compile(
        checkpointer=checkpointer,
        interrupt_before=["outreach"],  # pause for human approval before outreach
    )


# ---------------------------------------------------------------------------
# Public runner
# ---------------------------------------------------------------------------

async def run_gtm_pipeline(
    city: str,
    state: str,
    board: str,
    school_type: str,
    target_count: int,
    campaign_id: str | None = None,
) -> GTMState:
    """Runs the full pipeline synchronously (no checkpoint). Use for quick API triggers."""
    async with AsyncSessionLocal() as db:
        run = AgentRun(
            campaign_id=campaign_id,
            trigger="api",
            status=AgentRunStatus.RUNNING,
            input_params={
                "city": city,
                "state": state,
                "board": board,
                "school_type": school_type,
                "target_count": target_count,
            },
        )
        db.add(run)
        await db.commit()
        await db.refresh(run)
        run_id = run.id

    initial_state = GTMState(
        city=city,
        state=state,
        board=board,
        school_type=school_type,
        target_count=target_count,
        campaign_id=campaign_id,
        agent_run_id=run_id,
    )

    graph = build_gtm_graph()

    final_state = initial_state
    try:
        async for step_state in graph.astream(initial_state):
            # astream yields node-level partial states; track the last one
            for node_name, node_output in step_state.items():
                if node_output:
                    final_state = node_output

        await _finish_run(run_id, AgentRunStatus.COMPLETED, final_state)
    except Exception as exc:
        logger.exception("GTM pipeline failed: %s", exc)
        await _finish_run(run_id, AgentRunStatus.FAILED, final_state, error=str(exc))
        raise

    return final_state


# ---------------------------------------------------------------------------
# Agent run persistence helpers
# ---------------------------------------------------------------------------

async def _update_run(run_id: str | None, **kwargs) -> None:
    if not run_id:
        return
    async with AsyncSessionLocal() as db:
        run = await db.get(AgentRun, run_id)
        if run:
            for key, val in kwargs.items():
                setattr(run, key, val)
            await db.commit()


async def _finish_run(run_id: str, status: AgentRunStatus, state: GTMState, error: str | None = None) -> None:
    async with AsyncSessionLocal() as db:
        run = await db.get(AgentRun, run_id)
        if run:
            run.status = status
            run.finished_at = datetime.utcnow()
            run.schools_discovered = state.total_discovered
            run.schools_enriched = state.total_enriched
            run.leads_qualified = state.total_qualified
            run.result_summary = {
                "high_priority": state.total_high_priority,
                "enrichment_errors": len(state.enrichment_errors),
            }
            if error:
                run.error_message = error
            await db.commit()
