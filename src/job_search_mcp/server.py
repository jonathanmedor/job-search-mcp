"""FastMCP server exposing live job discovery and fit-scoring tools."""

from __future__ import annotations

import argparse
import asyncio
import hmac
import json
import os
import sys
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


def _env_truthy(name: str, default: bool = False) -> bool:
    val = os.getenv(name)
    if val is None:
        return default
    return val.strip().lower() in {"1", "true", "yes", "on"}


async def _send_json(
    send: Any,
    status: int,
    payload: dict[str, Any],
    extra_headers: list[tuple[bytes, bytes]] | None = None,
) -> None:
    body = json.dumps(payload).encode("utf-8")
    headers: list[tuple[bytes, bytes]] = [
        (b"content-type", b"application/json"),
        (b"content-length", str(len(body)).encode("ascii")),
        (b"cache-control", b"no-store"),
    ]
    if extra_headers:
        headers.extend(extra_headers)
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": body})


class BearerAuthMiddleware:
    """ASGI middleware providing /health and fail-closed Bearer token authentication.

    Reads ``MCP_AUTH_TOKEN`` from the environment (or an explicit ``auth_token``).
    Requests to ``GET /health`` return HTTP 200 without authentication so Cloud Run
    probes and browser checks succeed. All other HTTP requests require
    ``Authorization: Bearer <token>`` validated with constant-time comparison unless
    ``allow_unauthenticated=True`` (or ``MCP_ALLOW_UNAUTHENTICATED=true``) is
    explicitly enabled for local testing.
    """

    def __init__(
        self,
        app: Any,
        *,
        auth_token: str | None = None,
        allow_unauthenticated: bool | None = None,
        health_path: str = "/health",
    ) -> None:
        self.app = app
        self._explicit_token = auth_token
        self._explicit_allow_unauth = allow_unauthenticated
        self.health_path = health_path

    def _get_expected_token(self) -> str:
        if self._explicit_token is not None:
            return self._explicit_token.strip()
        return os.getenv("MCP_AUTH_TOKEN", "").strip()

    def _allow_unauthenticated(self) -> bool:
        if self._explicit_allow_unauth is not None:
            return self._explicit_allow_unauth
        return _env_truthy("MCP_ALLOW_UNAUTHENTICATED", default=False)

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        method = scope.get("method", "GET").upper()
        if path == self.health_path and method in {"GET", "HEAD"}:
            await _send_json(send, 200, {"status": "ok", "service": "job-search-mcp"})
            return

        expected = self._get_expected_token()
        if not expected:
            if self._allow_unauthenticated():
                await self.app(scope, receive, send)
                return
            await _send_json(
                send,
                503,
                {"error": "Server authentication is not configured (set MCP_AUTH_TOKEN)."},
            )
            return

        auth_header = ""
        for key, value in scope.get("headers", []):
            if key.lower() == b"authorization":
                auth_header = value.decode("latin-1").strip()
                break

        scheme, _, provided = auth_header.partition(" ")
        if scheme.lower() != "bearer" or not provided or not hmac.compare_digest(provided, expected):
            await _send_json(
                send,
                401,
                {"error": "Unauthorized"},
                extra_headers=[(b"www-authenticate", b'Bearer realm="job-search-mcp"')],
            )
            return

        await self.app(scope, receive, send)


def create_http_app(
    *,
    streamable_http_path: str | None = None,
    host: str = "0.0.0.0",
    stateless_http: bool = True,
    auth_token: str | None = None,
    allow_unauthenticated: bool | None = None,
) -> Any:
    """Build the ASGI application serving MCP over Streamable HTTP with Bearer auth."""
    path = streamable_http_path or os.getenv("MCP_PATH", "/mcp")
    transport_security = None
    allowed_hosts_raw = os.getenv("MCP_ALLOWED_HOSTS", "").strip()
    if allowed_hosts_raw:
        from mcp.server.transport_security import TransportSecuritySettings

        allowed_hosts = [h.strip() for h in allowed_hosts_raw.split(",") if h.strip()]
        transport_security = TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=allowed_hosts,
            validate_origin=False,
        )

    try:
        inner_app = mcp.streamable_http_app(
            streamable_http_path=path,
            stateless_http=stateless_http,
            transport_security=transport_security,
            host=host,
        )
    except TypeError:  # pragma: no cover - compatibility with mcp 1.x
        inner_app = mcp.streamable_http_app()

    return BearerAuthMiddleware(
        inner_app,
        auth_token=auth_token,
        allow_unauthenticated=allow_unauthenticated,
    )


def main(argv: list[str] | None = None) -> None:
    """Run the MCP server over stdio (default) or Streamable HTTP."""
    parser = argparse.ArgumentParser(description="Job Search MCP Server")
    parser.add_argument(
        "--transport",
        choices=["stdio", "streamable-http"],
        default=os.getenv("MCP_TRANSPORT", "stdio").strip().lower(),
        help="Transport protocol: 'stdio' for local clients, 'streamable-http' for remote HTTPS.",
    )
    parser.add_argument(
        "--host",
        default=os.getenv("HOST", "0.0.0.0"),
        help="Bind host for streamable-http transport (default: 0.0.0.0).",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.getenv("PORT", "8080")),
        help="Bind port for streamable-http transport (default: $PORT or 8080).",
    )
    parser.add_argument(
        "--path",
        default=os.getenv("MCP_PATH", "/mcp"),
        help="HTTP mount path for streamable-http transport (default: /mcp).",
    )
    args = parser.parse_args(argv)

    if args.transport == "streamable-http":
        import uvicorn

        if not os.getenv("MCP_AUTH_TOKEN", "").strip():
            if _env_truthy("MCP_ALLOW_UNAUTHENTICATED", default=False):
                print(
                    "WARNING: MCP_ALLOW_UNAUTHENTICATED=true with no MCP_AUTH_TOKEN; "
                    "requests will be served without authentication.",
                    file=sys.stderr,
                )
            else:
                print(
                    "WARNING: MCP_AUTH_TOKEN is unset; /mcp will fail closed (HTTP 503) "
                    "until MCP_AUTH_TOKEN is configured.",
                    file=sys.stderr,
                )

        asgi_app = create_http_app(streamable_http_path=args.path, host=args.host)
        uvicorn.run(asgi_app, host=args.host, port=args.port, log_level="info")
    else:
        mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
