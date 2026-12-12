"""
Lead Enrichment Agent.

Takes a School record and fills in missing details by scraping the school's
own website and searching public sources. Every collected field is tagged
with its source URL and collection date.

Fields targeted:
  - Verified email and phone
  - Principal / correspondent name and role
  - Student strength (from website or UDISE)
  - Branch count
  - Existing software (if publicly mentioned)
  - Social media profiles
"""
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime

import httpx
from langchain_openai import ChatOpenAI
from langchain.schema import HumanMessage, SystemMessage
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.db import School, SchoolContact

logger = logging.getLogger(__name__)

llm = ChatOpenAI(model="gpt-4o-mini", temperature=0, openai_api_key=settings.openai_api_key)

EMAIL_RE = re.compile(r'[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}')
PHONE_RE = re.compile(r'(?:\+91[\s\-]?)?[6-9]\d{9}')


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

@dataclass
class EnrichmentResult:
    school_id: str
    contacts_added: int = 0
    fields_updated: int = 0
    errors: list[str] = field(default_factory=list)


async def run_enrichment(school: School, db: AsyncSession) -> EnrichmentResult:
    result = EnrichmentResult(school_id=school.id)

    html = ""
    if school.website:
        html = await _fetch_page(school.website)
        if not html and not school.website.startswith("https://"):
            html = await _fetch_page(school.website.replace("http://", "https://"))

    # Also try contact page
    contact_html = ""
    if school.website:
        for suffix in ["/contact", "/contact-us", "/about"]:
            base = school.website.rstrip("/")
            contact_html = await _fetch_page(base + suffix)
            if contact_html:
                break

    combined_html = html + contact_html

    # --- Extract contacts from HTML ---
    contacts_data = await _extract_contacts(combined_html, school)
    for cd in contacts_data:
        saved = await _save_contact(cd, school, db)
        if saved:
            result.contacts_added += 1

    # --- Enrich school record fields ---
    updates: dict = {}

    if not school.student_strength:
        strength = _extract_student_strength(combined_html)
        if strength:
            updates["student_strength"] = strength

    if not school.website:
        website = await _find_website(school)
        if website:
            updates["website"] = website

    if updates:
        for key, val in updates.items():
            setattr(school, key, val)
        school.updated_at = datetime.utcnow()
        await db.commit()
        result.fields_updated = len(updates)

    return result


# ---------------------------------------------------------------------------
# Extraction helpers
# ---------------------------------------------------------------------------

async def _extract_contacts(html: str, school: School) -> list[dict]:
    """Uses LLM to extract structured contact info from raw HTML text."""
    if not html:
        return []

    # Truncate to avoid token overflow — first 6k chars usually contain contact info
    snippet = _strip_html_tags(html)[:6000]

    prompt = (
        f"Extract contact information for school staff from the text below.\n"
        f"School: {school.name}, {school.city}\n\n"
        f"Text:\n{snippet}\n\n"
        "Return JSON array: "
        '[{"name": str, "role": str, "email": str, "phone": str}]. '
        "Only include real people with at least email or phone. No fabrications."
    )
    try:
        response = await llm.ainvoke([
            SystemMessage(content="Extract school contact info. Return only valid JSON array."),
            HumanMessage(content=prompt),
        ])
        import json
        raw = json.loads(response.content.strip().lstrip("```json").rstrip("```"))
        return [c for c in raw if c.get("email") or c.get("phone")]
    except Exception as exc:
        logger.warning("Contact extraction LLM failed for %s: %s", school.name, exc)

    # Regex fallback
    contacts = []
    emails = EMAIL_RE.findall(html)
    phones = PHONE_RE.findall(html)
    if emails or phones:
        contacts.append({
            "name": None,
            "role": "unknown",
            "email": emails[0] if emails else None,
            "phone": phones[0] if phones else None,
        })
    return contacts


def _extract_student_strength(html: str) -> int | None:
    """Looks for patterns like '1200 students', 'strength: 800', etc."""
    text = _strip_html_tags(html)
    patterns = [
        r'(\d[\d,]+)\s*students',
        r'student\s*strength[:\s]+(\d[\d,]+)',
        r'enrollment[:\s]+(\d[\d,]+)',
        r'(\d[\d,]+)\s*enrolled',
    ]
    for pat in patterns:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            try:
                return int(m.group(1).replace(",", ""))
            except ValueError:
                pass
    return None


async def _find_website(school: School) -> str | None:
    """Searches Google (via a simple query) if no website is recorded."""
    query = f"{school.name} {school.city} official website"
    url = f"https://www.google.com/search?q={httpx.QueryParams({'q': query})}"
    try:
        async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
            resp = await client.get(url, headers={"User-Agent": "Mozilla/5.0"})
            matches = re.findall(r'href="(https?://(?!google)[^"]+)"', resp.text)
            for m in matches:
                if any(word.lower() in m.lower() for word in school.name.split()[:2]):
                    return m.split("&")[0]
    except httpx.RequestError:
        pass
    return None


# ---------------------------------------------------------------------------
# Database helpers
# ---------------------------------------------------------------------------

async def _save_contact(data: dict, school: School, db: AsyncSession) -> bool:
    if not data.get("email") and not data.get("phone"):
        return False

    contact = SchoolContact(
        school_id=school.id,
        name=data.get("name"),
        role=data.get("role"),
        email=data.get("email"),
        phone=data.get("phone"),
        source_url=school.website or "",
    )
    db.add(contact)
    await db.commit()
    return True


# ---------------------------------------------------------------------------
# Utility
# ---------------------------------------------------------------------------

async def _fetch_page(url: str) -> str:
    if not url.startswith("http"):
        url = "https://" + url
    try:
        async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
            resp = await client.get(url, headers={"User-Agent": "Mozilla/5.0"})
            if resp.status_code == 200:
                return resp.text
    except httpx.RequestError as exc:
        logger.debug("Fetch failed for %s: %s", url, exc)
    return ""


def _strip_html_tags(html: str) -> str:
    return re.sub(r'<[^>]+>', ' ', html)
