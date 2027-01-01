# Job Search MCP Server (`job-search-mcp`)

A lightweight, security-conscious **Model Context Protocol (MCP)** server written in Python that lets AI assistants (Google Antigravity, Claude Desktop, Cursor, etc.) discover, filter, and score live job openings directly from public ATS APIs (**Ashby**, **Greenhouse**, **Lever**) and **USAJOBS**.

Supports both:
- **Local `stdio` transport** (default) for desktop/CLI clients
- **Remote Streamable HTTP transport (`/mcp`)** with fail-closed Bearer token authentication for **Google Cloud Run** — making one deployment accessible across Antigravity Remote Agents (web & mobile), desktop App, CLI, IDE, and other devices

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
| `search_usajobs` | Searches official federal/public-sector openings via the USAJOBS API (optional free API key via env vars / Secret Manager). |
| `score_job_fit` | Scores any pasted job title & description (0–100) against a career track or custom skills list, returning matched and missing keywords. |

---

## Security & Design Practices
- **Fail-closed Bearer authentication (HTTP mode):** All requests to `/mcp` require `Authorization: Bearer <MCP_AUTH_TOKEN>`, verified in constant time with `hmac.compare_digest`. If `MCP_AUTH_TOKEN` is missing in HTTP mode, `/mcp` fails closed with HTTP `503` rather than serving unauthenticated traffic (unless `MCP_ALLOW_UNAUTHENTICATED=true` is explicitly set for local testing). Only `GET /healthz` is unauthenticated for Cloud Run health probes.
- **No hardcoded secrets or PII:** Secrets (`MCP_AUTH_TOKEN`, `USAJOBS_API_KEY`) are never committed (`.env`, `.firebaserc`, and `mcp_config.json` are gitignored and excluded in `.gcloudignore`) and are mounted on Cloud Run from **Google Cloud Secret Manager** via `--set-secrets`.
- **Stateless HTTP for serverless portability:** Runs Streamable HTTP with `stateless_http=True`, so Cloud Run can scale cleanly to zero and handle requests across cold starts and revisions.
- **Input validation:** Company board slugs are validated against a strict allowlist regex before constructing API URLs to prevent path injection / SSRF.
- **Public APIs only:** Uses official, unauthenticated public ATS JSON endpoints—no credential scraping or CAPTCHA bypassing.

---

## Quick Start (Local `stdio`)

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

### 3. Connect Locally (`stdio`) to Google Antigravity
Add the local entry from [`mcp_config.example.json`](./mcp_config.example.json) to `~/.gemini/config/mcp_config.json`:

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

---

## Remote Deployment (Streamable HTTP on Google Cloud Run)

Deploying to a standard billed Google Cloud project lets you use **Google Cloud Secret Manager** for your Bearer token (and optional `USAJOBS_API_KEY`) while keeping Cloud Run scaled to zero when idle.

### 1. Create the Bearer Token Secret in Secret Manager
```bash
PROJECT_ID="<YOUR_PROJECT_ID>"
REGION="us-east1"

# Generate and store a high-entropy 256-bit Bearer token (save a copy in your password manager)
TOKEN=$(python3 -c "import secrets; print(secrets.token_urlsafe(32))")
printf "%s" "$TOKEN" | gcloud secrets create job-search-mcp-token \
  --project="${PROJECT_ID}" --data-file=- --quiet
```

Grant your Cloud Run runtime service account `roles/secretmanager.secretAccessor` on `job-search-mcp-token`:
```bash
PROJECT_NUMBER=$(gcloud projects describe "${PROJECT_ID}" --format="value(projectNumber)" --quiet)
gcloud secrets add-iam-policy-binding job-search-mcp-token \
  --project="${PROJECT_ID}" \
  --member="serviceAccount:${PROJECT_NUMBER}-compute@developer.gserviceaccount.com" \
  --role="roles/secretmanager.secretAccessor" \
  --quiet
```

### 2. Package Dependencies & Deploy (`--no-build`)
```bash
pip install --target ./vendor --platform manylinux2014_x86_64 \
  --implementation cp --python-version 3.13 --only-binary=:all: \
  mcp httpx starlette uvicorn --quiet

CLOUDSDK_CORE_INTERACTIVE_UX_STYLE=OFF gcloud alpha run deploy job-search-mcp \
  --project="${PROJECT_ID}" \
  --source . --no-build --base-image=python313 --run-upload \
  --region="${REGION}" \
  --allow-unauthenticated \
  --min-instances=0 --max-instances=2 \
  --update-env-vars="PYTHONPATH=./vendor:./src" \
  --set-secrets="MCP_AUTH_TOKEN=job-search-mcp-token:latest" \
  --labels=managed-by=antigravity \
  --quiet
```

### 3. Connect from Any Device (Antigravity Remote Agents, App, CLI, IDE)
- **Antigravity UI (Web / App):** Switch **Settings → General → Interface Layout** to **Software Engineering**, open **Plugins → Installed → MCP Servers → Add MCP Server (+) → `+ Custom`**, then enter:
  - **Server URL:** `https://<YOUR-SERVICE-URL>/mcp`
  - **OAuth client:** `Automatic`
  - **Extra header (`+ Add extra header`):** `Authorization: Bearer <YOUR_TOKEN>`
- **Antigravity CLI:**
  ```bash
  agy mcp add job-search "https://<YOUR-SERVICE-URL>/mcp" \
    -H "Authorization: Bearer <YOUR_TOKEN>"
  ```
- **JSON config (`~/.gemini/config/mcp_config.json`):** See the `job-search-remote` block in [`mcp_config.example.json`](./mcp_config.example.json).

---

## Estimated Monthly Cost (Google Cloud Run + Secret Manager)

Linking a Google Cloud Billing account unlocks Secret Manager and full Cloud Run controls, **while still applying Google Cloud's Always Free tier every month** (usage is aggregated per billing account and resets monthly).

| Component | Monthly Always Free Tier | Pay-as-You-Go Beyond Free Tier (Tier 1, e.g. `us-east1`) | Typical Personal Usage (`~500–3,000` searches/mo) | Estimated Monthly Cost |
|---|---|---|---|---|
| **Cloud Run Requests** | First **2,000,000** requests/mo | `$0.40` / 1M requests | `< 3,000` requests/mo (`< 0.2%`) | **$0.00** |
| **Cloud Run Compute (CPU & RAM)** | First **180,000 vCPU-sec** + **360,000 GiB-sec**/mo | `~$0.000018–$0.000024` / vCPU-sec, `~$0.000002–$0.0000025` / GiB-sec | Scales to zero (`min-instances=0`); `~2–5s` active per search (`< 5%`) | **$0.00** |
| **Cloud Run Egress** | First **1 GiB**/mo (North America) | `~$0.12` / GiB | JSON responses (`~20–50 KB` each, `< 0.15 GiB`) | **$0.00** |
| **Secret Manager (Active Versions)** | First **6 active secret versions**/mo | `$0.06` / active version / mo | 1–2 active secrets (`MCP_AUTH_TOKEN`, optional `USAJOBS_API_KEY`) | **$0.00** |
| **Secret Manager (Access Ops)** | First **10,000 access ops**/mo | `$0.03` / 10,000 ops | Only fetched on container cold start (`< 500` ops/mo) | **$0.00** |
| **Total (Personal Use)** | — | — | — | **~$0.00 / month** |

### Cost Guardrails & Notes
- **Expected real-world range:** **$0.00/month** for single-user personal job search usage; typically **under $0.50–$1.00/month** even if you share the billing account with other projects, rotate extra secret versions without destroying old ones, or exceed free-tier logging/egress slightly.
- **Avoid accidental idle charges:** Keep `--min-instances=0` (scale to zero). Setting `--min-instances=1` keeps a container warm 24/7 and can cost ~$10–$30+/month.
- **Cap runaway traffic:** Keep `--max-instances=2` (or `1`) and enable Bearer token authentication (`MCP_AUTH_TOKEN`) so unauthorized requests are rejected immediately in milliseconds.
- **Set a billing budget alert:** Create a **$5/month Cloud Billing budget alert** in Google Cloud Console (**Billing → Budgets & alerts**) so you get emailed if usage ever approaches a few dollars.
- *Pricing verified against official [Cloud Run pricing](https://cloud.google.com/run/pricing) and [Secret Manager pricing](https://cloud.google.com/secret-manager/pricing); check Google Cloud's pricing pages for current rates in your chosen region.*

---

## Example Prompts Once Connected
- *"Use `search_ats_jobs` to find NYC or Remote GRC roles with fit score above 70."*
- *"Use `search_company_board` to check all security openings on `ashby:rogo` and `greenhouse:stripe`."*
- *"Use `score_job_fit` to score this job description against my `cybersecurity` track."*

---

## License
MIT
