"""Async HTTP clients for public ATS job board APIs and USAJOBS."""

from __future__ import annotations

import os
import re
from typing import Any

import httpx

from .models import JobListing

DEFAULT_TIMEOUT = 12.0
USER_AGENT = "job-search-mcp/0.1.0 (+https://modelcontextprotocol.io)"
SLUG_PATTERN = re.compile(r"^[a-zA-Z0-9._-]{1,80}$")
HTML_TAG_RE = re.compile(r"<[^>]+>")


def validate_slug(slug: str) -> str:
    """Validate an ATS company board slug to prevent URL path injection."""
    cleaned = slug.strip()
    if not SLUG_PATTERN.match(cleaned):
        raise ValueError(
            f"Invalid company board slug {slug!r}. Only letters, digits, '.', '_', and '-' are allowed."
        )
    return cleaned


def _strip_html(text: str, max_len: int = 280) -> str:
    if not text:
        return ""
    plain = HTML_TAG_RE.sub(" ", text)
    plain = re.sub(r"\s+", " ", plain).strip()
    return plain[:max_len] + ("..." if len(plain) > max_len else "")


async def fetch_ashby_board(
    client: httpx.AsyncClient, company_slug: str
) -> list[JobListing]:
    """Fetch public job postings from an Ashby job board."""
    slug = validate_slug(company_slug)
    url = f"https://api.ashbyhq.com/posting-api/job-board/{slug}"
    resp = await client.get(url, params={"includeCompensation": "true"})
    if resp.status_code == 404:
        return []
    resp.raise_for_status()
    data = resp.json()
    jobs: list[JobListing] = []
    for item in data.get("jobs", []):
        location = item.get("location") or ""
        is_remote = bool(item.get("isRemote")) or "remote" in location.lower()
        comp = ""
        comp_obj = item.get("compensation")
        if isinstance(comp_obj, dict):
            comp = comp_obj.get("compensationTierSummary") or ""
        jobs.append(
            JobListing(
                title=item.get("title", "").strip(),
                company=slug,
                location=location,
                url=item.get("jobUrl") or f"https://jobs.ashbyhq.com/{slug}/{item.get('id', '')}",
                source="ashby",
                department=item.get("department") or item.get("team") or "",
                employment_type=item.get("employmentType") or "",
                is_remote=is_remote,
                published_at=item.get("publishedAt") or "",
                compensation=comp,
                description_snippet=_strip_html(item.get("descriptionPlain") or item.get("descriptionHtml") or ""),
            )
        )
    return jobs


async def fetch_greenhouse_board(
    client: httpx.AsyncClient, company_slug: str
) -> list[JobListing]:
    """Fetch public job postings from a Greenhouse job board."""
    slug = validate_slug(company_slug)
    url = f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs"
    resp = await client.get(url)
    if resp.status_code == 404:
        return []
    resp.raise_for_status()
    data = resp.json()
    jobs: list[JobListing] = []
    for item in data.get("jobs", []):
        loc_obj = item.get("location") or {}
        location = loc_obj.get("name", "") if isinstance(loc_obj, dict) else str(loc_obj)
        is_remote = "remote" in location.lower()
        depts = [d.get("name", "") for d in item.get("departments", []) if isinstance(d, dict)]
        jobs.append(
            JobListing(
                title=item.get("title", "").strip(),
                company=slug,
                location=location,
                url=item.get("absolute_url", ""),
                source="greenhouse",
                department=", ".join(filter(None, depts)),
                is_remote=is_remote,
                published_at=item.get("updated_at") or "",
            )
        )
    return jobs


async def fetch_lever_board(
    client: httpx.AsyncClient, company_slug: str
) -> list[JobListing]:
    """Fetch public job postings from a Lever job board."""
    slug = validate_slug(company_slug)
    url = f"https://api.lever.co/v0/postings/{slug}"
    resp = await client.get(url, params={"mode": "json"})
    if resp.status_code == 404:
        return []
    resp.raise_for_status()
    items = resp.json()
    if not isinstance(items, list):
        return []
    jobs: list[JobListing] = []
    for item in items:
        cats = item.get("categories") or {}
        location = cats.get("location") or ""
        workplace = (item.get("workplaceType") or "").lower()
        is_remote = workplace == "remote" or "remote" in location.lower()
        jobs.append(
            JobListing(
                title=item.get("text", "").strip(),
                company=slug,
                location=location,
                url=item.get("hostedUrl", ""),
                source="lever",
                department=cats.get("department") or cats.get("team") or "",
                employment_type=cats.get("commitment") or "",
                is_remote=is_remote,
                description_snippet=_strip_html(item.get("descriptionPlain") or ""),
            )
        )
    return jobs


async def fetch_board(
    client: httpx.AsyncClient, ats: str, company_slug: str
) -> list[JobListing]:
    """Dispatch a fetch to the requested ATS provider."""
    provider = ats.strip().lower()
    if provider == "ashby":
        return await fetch_ashby_board(client, company_slug)
    if provider == "greenhouse":
        return await fetch_greenhouse_board(client, company_slug)
    if provider == "lever":
        return await fetch_lever_board(client, company_slug)
    raise ValueError(f"Unsupported ATS provider {ats!r}. Choose 'ashby', 'greenhouse', or 'lever'.")


async def fetch_usajobs(
    keyword: str,
    location: str = "",
    remote_only: bool = False,
    limit: int = 15,
) -> dict[str, Any]:
    """Query the official USAJOBS Search API (requires free API key in env)."""
    api_key = os.getenv("USAJOBS_API_KEY", "").strip()
    user_agent = os.getenv("USAJOBS_USER_AGENT", "").strip()
    if not api_key or not user_agent:
        return {
            "configured": False,
            "message": (
                "USAJOBS credentials not set. Request a free API key at "
                "https://developer.usajobs.gov/apirequest/ and set USAJOBS_API_KEY "
                "and USAJOBS_USER_AGENT in your MCP server env."
            ),
            "jobs": [],
        }

    params: dict[str, Any] = {
        "Keyword": keyword,
        "ResultsPerPage": max(1, min(limit, 50)),
    }
    if location:
        params["LocationName"] = location
    if remote_only:
        params["RemoteIndicator"] = "True"

    headers = {
        "Host": "data.usajobs.gov",
        "User-Agent": user_agent,
        "Authorization-Key": api_key,
    }
    async with httpx.AsyncClient(timeout=DEFAULT_TIMEOUT, headers=headers) as client:
        resp = await client.get("https://data.usajobs.gov/api/search", params=params)
        resp.raise_for_status()
        payload = resp.json()

    items = payload.get("SearchResult", {}).get("SearchResultItems", [])
    jobs: list[dict[str, Any]] = []
    for entry in items:
        desc = entry.get("MatchedObjectDescriptor", {})
        rem = desc.get("PositionRemuneration", [{}])
        comp = ""
        if rem and isinstance(rem, list):
            r0 = rem[0]
            lo, hi = r0.get("MinimumRange", ""), r0.get("MaximumRange", "")
            if lo and hi:
                comp = f"${lo} - ${hi} ({r0.get('RateIntervalCode', '')})"
        loc_display = desc.get("PositionLocationDisplay", "")
        listing = JobListing(
            title=desc.get("PositionTitle", ""),
            company=desc.get("OrganizationName", ""),
            location=loc_display,
            url=desc.get("PositionURI", ""),
            source="usajobs",
            department=desc.get("DepartmentName", ""),
            is_remote=remote_only or "remote" in loc_display.lower(),
            published_at=desc.get("PublicationStartDate", ""),
            compensation=comp,
            description_snippet=_strip_html(
                desc.get("UserArea", {}).get("Details", {}).get("JobSummary", "")
            ),
        )
        jobs.append(listing.to_dict())

    return {"configured": True, "count": len(jobs), "jobs": jobs}
