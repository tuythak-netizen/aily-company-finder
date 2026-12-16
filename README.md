# Aily Company Finder — Orvexa Prospect Research

Daily research and outreach dashboard for Indian CNC machining and precision-engineering prospects.

## What the updated workflow does

1. **Gmail Sent check runs first** for both `discover` and `send_approved` modes. It reads only Gmail's Sent folder (not Inbox or All Mail), checks the most recent 5,000 sent messages by default, and records recipient domains plus exact recipient email addresses.
2. Loads the local `seen_companies.json` and `company_history.json` exclusion registers, then checks all HubSpot company pages when a HubSpot token is configured.
3. Searches Indian CNC/manufacturing queries and attempts to build a pool of **200 live company websites**. Every collected website is scanned across the home page and relevant same-domain pages (contact, about, capability, products, RFQ, quality, etc.).
4. Sends the entire collected pool to the configured AI model in batches of 40. Model output is restricted to domains already in the researched pool; it cannot add new company names or websites to the shortlist.
5. Selects up to **15 prospects** only when the website evidence supports CNC manufacturing, customer-specific/drawing-based work, quotation/RFQ/OEM relevance, and actual manufacturing. If fewer than 15 qualify—or fewer than 200 websites can be researched—the report displays the actual count. It does not invent prospects to fill a quota.
6. Preserves the existing lead dashboard, filters, copy-email actions, bulk WhatsApp opening, outreach tracker, email drafts, Telegram digest, approved-email workflow, and pipeline-status API.

Unknown details such as employee count, named decision maker, monthly RFQ volume, and the prospect's current costing workflow remain marked **Not verified** until confirmed.

## Required GitHub Actions secrets

Add these in **Repository → Settings → Secrets and variables → Actions**:

| Secret | Required | Purpose |
|---|---:|---|
| `GMAIL_ADDRESS` | Yes for discovery and approved sending | Gmail account used for Sent-folder checking and SMTP |
| `GMAIL_APP_PASSWORD` | Yes for discovery and approved sending | Gmail app password (not the normal account password) |
| `GEMINI_API_KEY` | Recommended | Gemini candidate evidence analysis |
| `GROQ_API_KEY_1` | Optional fallback | Groq candidate evidence analysis |
| `GROQ_API_KEY_2` | Optional fallback | Second Groq fallback |
| `HUBSPOT_ACCESS_TOKEN` | Optional | Read-only HubSpot company duplicate check |
| `TELEGRAM_BOT_TOKEN` | Optional | Daily report notification |
| `TELEGRAM_CHAT_ID` | Optional | Telegram recipient/chat |

Gmail credentials are mandatory for discovery. If the Sent-folder check fails, the script stops before writing a new lead batch or sending approved messages.

## Required Vercel environment variables

Add these under **Vercel → Project → Settings → Environment Variables**:

| Variable | Purpose |
|---|---|
| `APPROVE_PIN` | A strong, private approval PIN used by the dashboard's send-workflow request |
| `GITHUB_TOKEN` | Fine-grained GitHub token used server-side only; grant this repository **Actions: Read and write** and **Contents: Read and write** |
| `GMAIL_ADDRESS` | Gmail SMTP sender account |
| `GMAIL_APP_PASSWORD` | Gmail app password |

The browser no longer stores or sends a GitHub PAT. The old token keys are cleared from browser storage when the dashboard loads. The server-side `/api/run-workflow` endpoint validates the approval PIN and dispatches the `daily.yml` workflow; its GitHub token is never returned to the browser.

## Workflow schedule and manual runs

- Scheduled run: 04:30 UTC (10:00 India Standard Time).
- Manual run: **Actions → Daily Orvexa Prospect Finder → Run workflow**.
- `discover`: Gmail duplicate check → local/HubSpot exclusions → research → full-pool AI review → up to 15 qualified records.
- `send_approved`: Gmail duplicate check → skip exact recipient addresses already present in Sent → send only the approved queue items.

The workflow is serialized with a concurrency group so two daily runs do not overwrite each other's data at the same time.

## Security improvements

- No hardcoded dashboard PIN and no GitHub PAT in browser storage.
- Server-side PIN comparison uses constant-time comparison; API endpoints apply same-origin checks, no-store/security headers, request throttling, body-size limits, and input validation.
- Website fetching rejects private/loopback/link-local destinations, validates redirect targets, limits redirects, restricts fetches to the company's domain, and caps page size.
- Frontend company data is HTML-escaped before insertion; only HTTP(S) links are rendered as links.
- Email sending remains approval-gated and validates recipient, subject, body, and batch size.

## Local validation

```bash
python -m py_compile fetch_daily.py
python -m unittest discover -s tests -v
node --check api/_security.js
node --check api/run-workflow.js
node --check api/send-email.js
node --check api/update-status.js
