# Job Search MCP Server (`job-search-mcp`)

A lightweight, security-conscious **Model Context Protocol (MCP)** server written in Python that lets AI assistants (Google Antigravity, Claude Desktop, Cursor, etc.) discover, filter, and score live job openings directly from public ATS APIs (**Ashby**, **Greenhouse**, **Lever**) and **USAJOBS**.

Built with preset tracks for:
- **GRC / Compliance & Risk Management** (`grc`)
- **Cybersecurity Analyst / SOC / Cyber Defense** (`cybersecurity`)
- **Quality Assurance & Compliance / IT Operations** (`qa_compliance`)
- **Desktop Support / IT Support** (`desktop_support`)

---

## Features & Exposed MCP Tools

| Tool | Description |
|---|---|
| `list_tracks` | Lists the built-in target career tracks, keywords, and curated default ATS boards. |
| `search_ats_jobs` | Concurrently queries public Ashby, Greenhouse, and Lever boards, filters by track/keywords/location/remote, deduplicates URLs, and ranks by fit score (0–100). |
| `search_company_board` | Queries any single company's public `ashby`, `greenhouse`, or `lever` board on demand. |
| `search_usajobs` | Searches official federal/public-sector openings via the USAJOBS API (optional free API key via env vars). |
| `score_job_fit` | Scores any pasted job title & description (0–100) against a career track or custom skills list, returning matched and missing keywords. |

---

## Security & Design Practices
- **No hardcoded secrets or PII:** Optional `USAJOBS_API_KEY` and `USAJOBS_USER_AGENT` are read strictly from environment variables (`.env` and `mcp_config.json` are gitignored).
- **Input validation:** Company board slugs are validated against a strict allowlist regex before constructing API URLs to prevent path injection / SSRF.
- **Public APIs only:** Uses official, unauthenticated public ATS JSON endpoints—no credential scraping or CAPTCHA bypassing.

---

## Quick Start

### 1. Install
```bash
git clone https://github.com/jonathanmedor/job-search-mcp.git
cd job-search-mcp
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

### 2. Run Tests
```bash
pytest
```

### 3. Connect to Google Antigravity (`mcp_config.json`)
Add the following entry to `~/.gemini/config/mcp_config.json` (see [`mcp_config.example.json`](./mcp_config.example.json)):

```json
{
  "mcpServers": {
    "job-search": {
      "command": "/ABSOLUTE/PATH/TO/job-search-mcp/.venv/bin/python",
      "args": ["-m", "job_search_mcp.server"],
      "env": {
        "USAJOBS_API_KEY": "",
        "USAJOBS_USER_AGENT": "your.email@example.com"
      }
    }
  }
}
```

Then restart or open a new Antigravity conversation (in the Antigravity App, view connected servers under **Plugins → Installed → MCP Servers** in the Software Engineering layout, or run `/mcp` in the CLI).

---

## Example Prompts Once Connected
- *"Use `search_ats_jobs` to find NYC or Remote GRC roles with fit score above 70."*
- *"Use `search_company_board` to check all security openings on `ashby:rogo` and `greenhouse:stripe`."*
- *"Use `score_job_fit` to score this job description against my `cybersecurity` track."*

---

## License
MIT
