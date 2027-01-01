"""Keyword matching, filtering, and fit-scoring helpers."""

from __future__ import annotations

from .models import JobListing, TRACK_PRESETS


def score_listing(
    title: str,
    description: str = "",
    track: str | None = None,
    custom_skills: list[str] | None = None,
) -> tuple[int, list[str], list[str]]:
    """Score a job's relevance (0-100) against a target track and/or custom skills.

    Returns (score, matched_keywords, missing_keywords).
    """
    title_l = title.lower()
    haystack = f"{title_l} {description.lower()}"

    title_kws: list[str] = []
    skill_kws: list[str] = []

    if track and track in TRACK_PRESETS:
        preset = TRACK_PRESETS[track]
        title_kws = list(preset["title_keywords"])
        skill_kws = list(preset["skill_keywords"])
    else:
        for preset in TRACK_PRESETS.values():
            title_kws.extend(preset["title_keywords"])
            skill_kws.extend(preset["skill_keywords"])

    if custom_skills:
        skill_kws = [s.strip().lower() for s in custom_skills if s.strip()]

    # Deduplicate while preserving order
    seen: set[str] = set()
    unique_skills = [k for k in skill_kws if not (k in seen or seen.add(k))]

    title_hits = [kw for kw in dict.fromkeys(title_kws) if kw in title_l]
    skill_hits = [kw for kw in unique_skills if kw in haystack]
    missing = [kw for kw in unique_skills if kw not in haystack][:10]

    # Weighted score: strong title match (up to 60 pts) + skill overlap (up to 40 pts)
    title_score = min(60, len(title_hits) * 35) if title_hits else 0
    if unique_skills:
        skill_ratio = len(skill_hits) / min(len(unique_skills), 8)
        skill_score = min(40, int(round(skill_ratio * 40)))
    else:
        skill_score = 0

    total = min(100, title_score + skill_score)
    matched = list(dict.fromkeys(title_hits + skill_hits))
    return total, matched, missing


def matches_filters(
    job: JobListing,
    track: str | None = None,
    query: str = "",
    location: str = "",
    remote_only: bool = False,
) -> bool:
    """Return True if a JobListing passes track, query, location, and remote filters."""
    title_l = job.title.lower()
    loc_l = job.location.lower()
    text_l = f"{title_l} {job.department.lower()} {job.description_snippet.lower()}"

    if remote_only and not job.is_remote:
        return False

    if location:
        loc_terms = [t.strip().lower() for t in location.split(",") if t.strip()]
        if loc_terms and not any(term in loc_l for term in loc_terms):
            if not (job.is_remote and any(t in ("remote", "us", "united states") for t in loc_terms)):
                return False

    if query:
        q_terms = [t.strip().lower() for t in query.split() if t.strip()]
        if not all(t in text_l for t in q_terms):
            return False

    if track and track in TRACK_PRESETS:
        preset = TRACK_PRESETS[track]
        if not any(kw in title_l for kw in preset["title_keywords"]):
            return False

    return True
