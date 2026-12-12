"""
Lead Discovery Agent.

Takes a DiscoveryRequest and returns a list of School records saved to the database.
Sources searched (in order):
  1. CBSE affiliation directory (public HTML)
  2. UDISE+ open data (public JSON/CSV)
  3. Google Places API (optional — requires GOOGLE_PLACES_API_KEY)

Each discovered school is deduplicated on (name, city) before saving.
"""
import hashlib
import logging
import re
from dataclasses import dataclass, field

import httpx
from langchain_openai import ChatOpenAI
from langchain.schema import HumanMessage, SystemMessage
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.db import BoardType, School, SchoolType

logger = logging.getLogger(__name__)

llm = ChatOpenAI(
    model="claude-sonnet-4-6",  # swap to gpt-4o if using OpenAI
    temperature=0,
    openai_api_key=settings.openai_api_key,
)


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

@dataclass
class DiscoveryRequest:
    city: str
    state: str
    board: BoardType
    school_type: SchoolType = SchoolType.PRIVATE
    target_count: int = 100
    min_students: int | None = None
    max_students: int | None = None


@dataclass
class DiscoveryResult:
    schools_found: int = 0
    schools_saved: int = 0
    schools_skipped_duplicate: int = 0
    errors: list[str] = field(default_factory=list)


async def run_discovery(
    request: DiscoveryRequest,
    db: AsyncSession,
) -> DiscoveryResult:
    result = DiscoveryResult()
    raw_schools: list[dict] = []

    # --- Source 1: CBSE directory ---
    if request.board in (BoardType.CBSE, BoardType.CBSE):
        cbse_schools = await _search_cbse_directory(request)
        raw_schools.extend(cbse_schools)
        logger.info("CBSE directory returned %d records", len(cbse_schools))

    # --- Source 2: Google Places (if key configured) ---
    if settings.google_places_api_key and len(raw_schools) < request.target_count:
        places_schools = await _search_google_places(request)
        raw_schools.extend(places_schools)
        logger.info("Google Places returned %d records", len(places_schools))

    # --- Source 3: LLM-assisted extraction fallback ---
    if len(raw_schools) < 10:
        llm_schools = await _llm_fallback_discovery(request)
        raw_schools.extend(llm_schools)
        logger.info("LLM fallback returned %d records", len(llm_schools))

    result.schools_found = len(raw_schools)

    # Deduplicate within batch
    seen: set[str] = set()
    deduped: list[dict] = []
    for s in raw_schools:
        key = _dedup_key(s.get("name", ""), s.get("city", request.city))
        if key not in seen:
            seen.add(key)
            deduped.append(s)

    # Save to database (skip records already present)
    for raw in deduped[: request.target_count]:
        saved = await _save_school(raw, request, db)
        if saved:
            result.schools_saved += 1
        else:
            result.schools_skipped_duplicate += 1

    return result


# ---------------------------------------------------------------------------
# Source implementations
# ---------------------------------------------------------------------------

async def _search_cbse_directory(request: DiscoveryRequest) -> list[dict]:
    """
    Queries the public CBSE affiliation search.
    URL pattern observed at cbseaff.nic.in — no auth required.
    Returns raw dicts; enrichment agent fills in missing fields later.
    """
    schools: list[dict] = []
    state_map = {
        "Karnataka": "09",
        "Tamil Nadu": "33",
        "Telangana": "36",
        "Maharashtra": "27",
        "Delhi": "07",
    }
    state_code = state_map.get(request.state, "")

    url = "https://cbseaff.nic.in/cbse_aff/schdir_Report/userview.aspx"
    params = {
        "statename": request.state,
        "distname": request.city,
        "type": "P" if request.school_type == SchoolType.PRIVATE else "G",
    }

    try:
        async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
            resp = await client.get(url, params=params)
            if resp.status_code == 200:
                schools = _parse_cbse_html(resp.text, request)
    except httpx.RequestError as exc:
        logger.warning("CBSE directory request failed: %s", exc)

    return schools


def _parse_cbse_html(html: str, request: DiscoveryRequest) -> list[dict]:
    """
    Minimal HTML extraction — looks for table rows with school names.
    A full implementation should use BeautifulSoup; added as dependency if needed.
    """
    schools: list[dict] = []
    # Regex matches table cells containing affiliation numbers and names
    pattern = re.compile(
        r'<td[^>]*>\s*(\d{7})\s*</td>\s*<td[^>]*>(.*?)</td>\s*<td[^>]*>(.*?)</td>',
        re.IGNORECASE | re.DOTALL,
    )
    for match in pattern.finditer(html):
        affno, name, address = match.groups()
        name = re.sub(r'<[^>]+>', '', name).strip()
        address = re.sub(r'<[^>]+>', '', address).strip()
        if name:
            schools.append({
                "name": name,
                "city": request.city,
                "state": request.state,
                "board": request.board.value,
                "school_type": request.school_type.value,
                "affiliation_number": affno,
                "address": address,
                "source_name": "cbse_directory",
                "source_url": "https://cbseaff.nic.in/cbse_aff/schdir_Report/userview.aspx",
            })
    return schools


async def _search_google_places(request: DiscoveryRequest) -> list[dict]:
    """
    Uses Google Places Text Search to find schools in the target city.
    Requires a valid GOOGLE_PLACES_API_KEY with Places API enabled.
    """
    schools: list[dict] = []
    query = f"{request.board.value} school {request.city} {request.state} India"
    url = "https://maps.googleapis.com/maps/api/place/textsearch/json"

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.get(url, params={
                "query": query,
                "key": settings.google_places_api_key,
                "type": "school",
            })
            data = resp.json()
            for place in data.get("results", []):
                schools.append({
                    "name": place.get("name", ""),
                    "city": request.city,
                    "state": request.state,
                    "board": request.board.value,
                    "school_type": request.school_type.value,
                    "address": place.get("formatted_address", ""),
                    "source_name": "google_places",
                    "source_url": f"https://maps.google.com/?place_id={place.get('place_id', '')}",
                })
    except httpx.RequestError as exc:
        logger.warning("Google Places request failed: %s", exc)

    return schools


async def _llm_fallback_discovery(request: DiscoveryRequest) -> list[dict]:
    """
    Asks the LLM to recall well-known schools in the target city.
    Used only as a fallback when structured sources return < 10 results.
    All LLM-generated records are marked unverified and enriched later.
    """
    prompt = (
        f"List up to 20 real, well-known private {request.board.value} schools in "
        f"{request.city}, {request.state}, India. "
        "Return JSON: [{\"name\": str, \"address\": str, \"website\": str}]. "
        "Only include schools you are confident exist. No fabrications."
    )
    try:
        response = await llm.ainvoke([
            SystemMessage(content="You are a school data assistant. Return only valid JSON."),
            HumanMessage(content=prompt),
        ])
        import json
        raw = json.loads(response.content)
        schools = []
        for item in raw:
            if item.get("name"):
                schools.append({
                    "name": item["name"],
                    "city": request.city,
                    "state": request.state,
                    "board": request.board.value,
                    "school_type": request.school_type.value,
                    "address": item.get("address", ""),
                    "website": item.get("website", ""),
                    "source_name": "llm_recall",
                    "source_url": "",
                })
        return schools
    except Exception as exc:
        logger.warning("LLM fallback discovery failed: %s", exc)
        return []


# ---------------------------------------------------------------------------
# Database helpers
# ---------------------------------------------------------------------------

def _dedup_key(name: str, city: str) -> str:
    normalized = re.sub(r'\W+', '', f"{name}{city}").lower()
    return hashlib.md5(normalized.encode()).hexdigest()


async def _save_school(raw: dict, request: DiscoveryRequest, db: AsyncSession) -> bool:
    """Returns True if newly inserted, False if duplicate skipped."""
    # Check for existing record
    stmt = select(School).where(
        School.name == raw["name"],
        School.city == raw.get("city", request.city),
    )
    existing = (await db.execute(stmt)).scalar_one_or_none()
    if existing:
        return False

    school = School(
        name=raw["name"],
        city=raw.get("city", request.city),
        state=raw.get("state", request.state),
        address=raw.get("address"),
        board=BoardType(raw.get("board", request.board.value)),
        school_type=SchoolType(raw.get("school_type", request.school_type.value)),
        website=raw.get("website"),
        affiliation_number=raw.get("affiliation_number"),
        source_url=raw.get("source_url"),
        source_name=raw.get("source_name"),
        extra_data=raw.get("extra_data"),
    )
    db.add(school)
    await db.commit()
    await db.refresh(school)
    return True
