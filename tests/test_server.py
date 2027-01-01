"""Unit tests for job-search-mcp validation, filtering, scoring, and tools."""

from __future__ import annotations

import asyncio
import json
import httpx
import pytest

from job_search_mcp.clients import validate_slug
from job_search_mcp.models import JobListing
from job_search_mcp.scoring import matches_filters, score_listing
from job_search_mcp.server import create_http_app, list_tracks, score_job_fit, search_usajobs


def test_validate_slug_accepts_valid_names():
    assert validate_slug("rogo") == "rogo"
    assert validate_slug("tessera-labs") == "tessera-labs"
    assert validate_slug("kraken.com") == "kraken.com"


@pytest.mark.parametrize("bad_slug", ["", "../etc/passwd", "foo/bar", "a?b=1", "has space"])
def test_validate_slug_rejects_injection(bad_slug: str):
    with pytest.raises(ValueError):
        validate_slug(bad_slug)


def test_score_listing_grc_high_fit():
    score, matched, missing = score_listing(
        title="GRC Analyst",
        description="Manage SOC 2, ISO 27001, vendor risk assessments, and internal controls in FinTech.",
        track="grc",
    )
    assert score >= 60
    assert "grc" in matched
    assert "soc 2" in matched
    assert isinstance(missing, list)


def test_matches_filters_location_and_remote():
    nyc_job = JobListing(
        title="IT Support Specialist",
        company="rogo",
        location="New York City",
        url="https://example.com/1",
        source="ashby",
        is_remote=False,
    )
    remote_job = JobListing(
        title="Information Security Analyst",
        company="playerzero",
        location="United States",
        url="https://example.com/2",
        source="ashby",
        is_remote=True,
    )

    assert matches_filters(nyc_job, track="desktop_support", location="New York,Remote")
    assert not matches_filters(nyc_job, track="desktop_support", remote_only=True)
    assert matches_filters(remote_job, track="cybersecurity", location="New York,Remote", remote_only=True)
    assert not matches_filters(remote_job, track="desktop_support")


def test_list_tracks_returns_all_four_presets():
    res = list_tracks()
    assert set(res["tracks"].keys()) == {"grc", "cybersecurity", "qa_compliance", "desktop_support"}
    assert len(res["default_boards"]) >= 15


def test_score_job_fit_custom_skills():
    res = score_job_fit(
        title="SOC Analyst II",
        description="Hands-on SIEM log analysis with Splunk, MITRE ATT&CK, and incident response.",
        track="cybersecurity",
        custom_skills=["Splunk", "SIEM", "MITRE", "CySA+"],
    )
    assert res["fit_score"] >= 60
    assert "splunk" in res["matched_keywords"]
    assert "cysa+" in res["missing_keywords"]


def test_usajobs_graceful_when_unconfigured(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("USAJOBS_API_KEY", raising=False)
    monkeypatch.delenv("USAJOBS_USER_AGENT", raising=False)
    res = asyncio.run(search_usajobs(keyword="Cybersecurity"))
    assert res["configured"] is False
    assert res["jobs"] == []


def _parse_mcp_response(resp: httpx.Response) -> dict:
    """Parse either plain JSON or SSE-framed JSON-RPC response from Streamable HTTP."""
    ctype = resp.headers.get("content-type", "")
    if "application/json" in ctype:
        return resp.json()
    for line in resp.text.splitlines():
        if line.startswith("data:"):
            data = line[len("data:"):].strip()
            if data:
                return json.loads(data)
    raise AssertionError(f"Could not parse MCP response: {ctype!r} / {resp.text!r}")


@pytest.mark.asyncio
async def test_http_healthz_is_public_and_mcp_fails_closed_without_token(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("MCP_AUTH_TOKEN", raising=False)
    monkeypatch.delenv("MCP_ALLOW_UNAUTHENTICATED", raising=False)
    app = create_http_app()

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        health = await client.get("/healthz")
        assert health.status_code == 200
        assert health.json()["status"] == "ok"

        mcp_resp = await client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        assert mcp_resp.status_code == 503


@pytest.mark.asyncio
async def test_http_bearer_auth_and_streamable_mcp_roundtrip():
    token = "test-secret-token-12345"
    app = create_http_app(auth_token=token)

    # Start the inner Starlette lifespan so StreamableHTTPSessionManager is active
    async with app.app.router.lifespan_context(app.app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            mcp_headers = {
                "Accept": "application/json, text/event-stream",
                "Content-Type": "application/json",
            }
            init_payload = {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {},
                    "clientInfo": {"name": "pytest", "version": "1.0"},
                },
            }

            # Missing auth header -> 401
            r_missing = await client.post("/mcp", headers=mcp_headers, json=init_payload)
            assert r_missing.status_code == 401
            assert "Bearer" in r_missing.headers.get("www-authenticate", "")

            # Wrong token -> 401
            r_wrong = await client.post(
                "/mcp",
                headers={**mcp_headers, "Authorization": "Bearer wrong-token"},
                json=init_payload,
            )
            assert r_wrong.status_code == 401

            # Valid Bearer token -> 200 initialize + tools/list
            authed_headers = {**mcp_headers, "Authorization": f"Bearer {token}"}
            r_init = await client.post("/mcp", headers=authed_headers, json=init_payload)
            assert r_init.status_code == 200
            init_body = _parse_mcp_response(r_init)
            assert init_body["result"]["serverInfo"]["name"] == "job-search-mcp"

            r_tools = await client.post(
                "/mcp",
                headers=authed_headers,
                json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
            )
            assert r_tools.status_code == 200
            tools_body = _parse_mcp_response(r_tools)
            tool_names = {t["name"] for t in tools_body["result"]["tools"]}
            assert tool_names == {
                "list_tracks",
                "search_ats_jobs",
                "search_company_board",
                "search_usajobs",
                "score_job_fit",
            }


@pytest.mark.asyncio
async def test_http_allow_unauthenticated_opt_in(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("MCP_AUTH_TOKEN", raising=False)
    app = create_http_app(allow_unauthenticated=True)

    async with app.app.router.lifespan_context(app.app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            resp = await client.post(
                "/mcp",
                headers={"Accept": "application/json, text/event-stream"},
                json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
            )
            assert resp.status_code == 200
            body = _parse_mcp_response(resp)
            assert len(body["result"]["tools"]) == 5
