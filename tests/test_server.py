"""Unit tests for job-search-mcp validation, filtering, scoring, and tools."""

from __future__ import annotations

import asyncio
import pytest

from job_search_mcp.clients import validate_slug
from job_search_mcp.models import JobListing
from job_search_mcp.scoring import matches_filters, score_listing
from job_search_mcp.server import list_tracks, score_job_fit, search_usajobs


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
