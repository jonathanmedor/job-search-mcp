"""Data models, default ATS board presets, and target career tracks."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(slots=True)
class JobListing:
    """Normalized representation of a job posting across ATS providers."""

    title: str
    company: str
    location: str
    url: str
    source: str
    department: str = ""
    employment_type: str = ""
    is_remote: bool = False
    published_at: str = ""
    compensation: str = ""
    description_snippet: str = ""
    fit_score: int = 0
    matched_keywords: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


TRACK_PRESETS: dict[str, dict[str, Any]] = {
    "grc": {
        "label": "GRC / Compliance & Risk Management",
        "title_keywords": [
            "grc",
            "governance",
            "compliance",
            "risk",
            "audit",
            "third-party",
            "tprm",
            "trust",
            "regulatory",
            "assurance",
        ],
        "skill_keywords": [
            "soc 2",
            "iso 27001",
            "nist",
            "risk assessment",
            "vendor risk",
            "third-party",
            "internal controls",
            "audit",
            "compliance",
            "policy",
            "governance",
            "fintech",
            "financial",
            "vanta",
            "drata",
            "gdpr",
            "questionnaire",
        ],
    },
    "cybersecurity": {
        "label": "Cybersecurity Analyst / SOC / Cyber Defense",
        "title_keywords": [
            "security analyst",
            "cybersecurity",
            "cyber defense",
            "soc analyst",
            "infosec",
            "information security",
            "detection",
            "incident response",
            "vulnerability",
        ],
        "skill_keywords": [
            "siem",
            "splunk",
            "cysa",
            "incident response",
            "vulnerability",
            "log analysis",
            "threat detection",
            "mitre",
            "edr",
            "iam",
            "active directory",
            "network security",
            "endpoint",
            "soc 2",
            "nist",
            "alert triage",
        ],
    },
    "qa_compliance": {
        "label": "Quality Assurance & Compliance / IT Operations",
        "title_keywords": [
            "quality assurance",
            "qa",
            "compliance auditor",
            "compliance testing",
            "it operations",
            "support engineer",
            "systems operations",
        ],
        "skill_keywords": [
            "quality assurance",
            "testing",
            "validation",
            "compliance",
            "audit",
            "root cause",
            "defect",
            "jira",
            "workflow",
            "fintech",
            "regulatory",
            "controls",
            "automation",
        ],
    },
    "desktop_support": {
        "label": "Desktop Support / IT Support",
        "title_keywords": [
            "desktop support",
            "it support",
            "help desk",
            "helpdesk",
            "service desk",
            "support engineer",
            "it technician",
            "it specialist",
            "workplace it",
        ],
        "skill_keywords": [
            "windows",
            "macos",
            "active directory",
            "entra",
            "okta",
            "microsoft 365",
            "m365",
            "intune",
            "jamf",
            "mdm",
            "ticketing",
            "zendesk",
            "networking",
            "tcp/ip",
            "vpn",
            "onboarding",
            "hardware",
            "sla",
        ],
    },
}

# Curated public ATS boards (unauthenticated JSON APIs) focused on FinTech, Security, and Tech
DEFAULT_BOARDS: list[tuple[str, str]] = [
    # Ashby
    ("ashby", "rogo"),
    ("ashby", "playerzero"),
    ("ashby", "siepe"),
    ("ashby", "april"),
    ("ashby", "rillet"),
    ("ashby", "plaid"),
    ("ashby", "voleon"),
    ("ashby", "newtonx"),
    ("ashby", "tessera-labs"),
    ("ashby", "leadbank"),
    ("ashby", "vanta"),
    ("ashby", "artemis"),
    # Greenhouse
    ("greenhouse", "stripe"),
    ("greenhouse", "datadog"),
    ("greenhouse", "cloudflare"),
    ("greenhouse", "robinhood"),
    ("greenhouse", "chime"),
    ("greenhouse", "brex"),
    ("greenhouse", "mercury"),
    # Lever
    ("lever", "wealthfront"),
    ("lever", "palantir"),
]
