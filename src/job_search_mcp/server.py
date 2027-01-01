"""FastMCP server exposing live job discovery and fit-scoring tools."""

from __future__ import annotations

import asyncio
from typing import Any

import httpx
try:
    from mcp.server.mcpserver import MCPServer as _MCPServer
except ImportError:  # pragma: no cover - compatibility with mcp 1.x
    from mcp.server.fastmcp import FastMCP as _MCPServer  # type: ignore[no-redef]

from .clients import DEFAULT_TIMEOUT, USER_AGENT, fetch_board, fetch_usajobs
from .models import DEFAULT_BOARDS, JobListing, TRACK_PRESETS
from .scoring import matches_filters, score_listing

mcp = _MCPServer(
    "job-search-mcp",
    instructions=(
        "Search live public ATS boards (Ashby, Greenhouse, Lever) and USAJOBS "
        "for GRC/Compliance, Cybersecurity/SOC, QA & Compliance/IT Ops, and Desktop Support roles."
    ),
)


@mcp.tool()
def list_tracks() -> dict[str, Any]:
    """List built-in target job tracks, their keywords, and the default ATS boards."""
    return {
        "tracks": {
            key: {
                "label": val["label"],
                "title_keywords": val["title_keywords"],
                "sample_skills": val["skill_keywords"][:8],
            }
            for key, val in TRACK_PRESETS.items()
        },
        "default_boards": [f"{ats}:{slug}" for ats, slug in DEFAULT_BOARDS],
    }


@mcp.tool()
async def search_ats_jobs(
    track: str = "",
    query: str = "",
    location: str = "New York,Remote,United States",
    remote_only: bool = False,
    boards: list[str] | None = None,
    limit: int = 20,
) -> dict[str, Any]:
    """Search live public Ashby, Greenhouse, and Lever job boards concurrently.

    Args:
        track: Optional preset track ('grc', 'cybersecurity', 'qa_compliance', 'desktop_support').
        query: Optional space-separated keywords that must appear in the role title/department/snippet.
        location: Comma-separated location filters (e.g. 'New York,Remote'). Leave empty for all locations.
        remote_only: If True, return only remote postings.
        boards: Optional list of 'ats:slug' strings (e.g. ['ashby:rogo', 'greenhouse:stripe']).
                Defaults to the curated FinTech/Security/Tech board list.
        limit: Maximum number of ranked results to return (1-50).
    """
    track_key = track.strip().lower()
    if track_key and track_key not in TRACK_PRESETS:
        return {
            "error": f"Unknown track {track!r}. Valid tracks: {list(TRACK_PRESETS.keys())}",
            "jobs": [],
        }

    target_boards: list[tuple[str, str]] = []
    if boards:
        for entry in boards:
            if ":" not in entry:
                continue
            ats, slug = entry.split(":", 1)
            target_boards.append((ats.strip().lower(), slug.strip()))
    else:
        target_boards = list(DEFAULT_BOARDS)

    errors: list[str] = []
    all_jobs: list[JobListing] = []

    async with httpx.AsyncClient(
        timeout=DEFAULT_TIMEOUT, headers={"User-Agent": USER_AGENT}
    ) as client:
        tasks = [fetch_board(client, ats, slug) for ats, slug in target_boards]
        results = await asyncio.gather(*tasks, return_exceptions=True)

    for (ats, slug), res in zip(target_boards, results):
        if isinstance(res, Exception):
            errors.append(f"{ats}:{slug} -> {type(res).__name__}: {res}")
        else:
            all_jobs.extend(res)

    seen_urls: set[str] = set()
    matched: list[JobListing] = []
    for job in all_jobs:
        if job.url in seen_urls:
            continue
        if not matches_filters(
            job,
            track=track_key or None,
            query=query,
            location=location,
            remote_only=remote_only,
        ):
            continue
        score, kws, _ = score_listing(
            job.title,
            f"{job.department} {job.description_snippet}",
            track=track_key or None,
        )
        job.fit_score = score
        job.matched_keywords = kws
        seen_urls.add(job.url)
        matched.append(job)

    matched.sort(key=lambda j: (j.fit_score, j.published_at), reverse=True)
    capped = matched[: max(1, min(limit, 50))]

    return {
        "track": track_key or "all",
        "boards_queried": len(target_boards),
        "total_matches": len(matched),
        "returned": len(capped),
        "errors": errors,
        "jobs": [j.to_dict() for j in capped],
    }


@mcp.tool()
async def search_company_board(
    ats: str,
    company_slug: str,
    query: str = "",
    location: str = "",
    limit: int = 25,
) -> dict[str, Any]:
    """Query a single company's public Ashby, Greenhouse, or Lever job board.

    Args:
        ats: Provider name ('ashby', 'greenhouse', or 'lever').
        company_slug: Company identifier in the board URL (e.g. 'rogo', 'stripe', 'wealthfront').
        query: Optional keyword filter.
        location: Optional comma-separated location filter.
        limit: Maximum results to return (1-50).
    """
    async with httpx.AsyncClient(
        timeout=DEFAULT_TIMEOUT, headers={"User-Agent": USER_AGENT}
    ) as client:
        jobs = await fetch_board(client, ats, company_slug)

    filtered = [
        j
        for j in jobs
        if matches_filters(j, query=query, location=location)
    ][: max(1, min(limit, 50))]

    return {
        "ats": ats.lower(),
        "company_slug": company_slug,
        "total_openings": len(jobs),
        "returned": len(filtered),
        "jobs": [j.to_dict() for j in filtered],
    }


@mcp.tool()
async def search_usajobs(
    keyword: str,
    location: str = "New York, NY",
    remote_only: bool = False,
    limit: int = 15,
) -> dict[str, Any]:
    """Search federal and public-sector job openings via the official USAJOBS API.

    Requires USAJOBS_API_KEY and USAJOBS_USER_AGENT environment variables.
    """
    return await fetch_usajobs(
        keyword=keyword,
        location=location,
        remote_only=remote_only,
        limit=limit,
    )


@mcp.tool()
def score_job_fit(
    title: str,
    description: str,
    track: str = "",
    custom_skills: list[str] | None = None,
) -> dict[str, Any]:
    """Score a job title and description (0-100) against a career track or custom skills."""
    track_key = track.strip().lower()
    if track_key and track_key not in TRACK_PRESETS:
        return {"error": f"Unknown track {track!r}. Valid tracks: {list(TRACK_PRESETS.keys())}"}

    score, matched, missing = score_listing(
        title=title,
        description=description,
        track=track_key or None,
        custom_skills=custom_skills,
    )
    return {
        "title": title,
        "track": track_key or "all",
        "fit_score": score,
        "matched_keywords": matched,
        "missing_keywords": missing,
    }


def main() -> None:
    """Run the MCP server over stdio transport."""
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
