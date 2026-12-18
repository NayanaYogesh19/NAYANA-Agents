# Creative Review Agent

A chat assistant that checks a marketing creative against a client's own brand rules and feedback before the client sees it.

## What it does

- **Chat, not forms.** Drop a file, answer one or two quick questions, get a review.
- **Eight standard areas:** logo, colour, typography, layout, imagery, text and names, readability, platform fit.
- **Marked-up creative** with numbered points. Each shows severity, the fix, and the rule and source behind it.
- **Verdict:** Ready for Client Review, Needs Improvements, or Major Corrections Required.
- **Version comparison:** upload a corrected file and see what is fixed, still open and new.
- **Colour DNA:** the colours measured in the design against the brand palette.
- **Ask the rulebook** in the chat, set a point aside with a reason, download PDF or HTML reports.

It supports a human reviewer and does not guarantee client approval.

## Client accounts

One agent serves every client. Pick the account at the top of the screen; each has its own rules, logo, instructions, conversations, uploads and history.

- One folder under `knowledge/clients/` is one account. The list updates on the next page load, with no rebuild.
- The browser sends the account ID with every message, upload and set-aside. The server refuses a conversation that belongs to another account.
- An account with no approved rules is listed as not connected. It cannot review or answer rule questions.

```
python scripts/manage_account.py list
python scripts/manage_account.py add acme --id ACM --name "Acme" --logo logo.png
python scripts/manage_account.py update acme --instructions "Use British English."
python scripts/manage_account.py disable acme
```

Then add its rules in `knowledge/clients/acme/records/` (see [knowledge/README.md](knowledge/README.md)). Instructions are used by the AI layer only.

The access code is shared: anyone who can open the app can choose any account.

## Two layers of checking

| Layer | Needs a key | Checks |
|---|---|---|
| Measured by code | No | Approved names and taglines, fonts (PDF, PPTX), text contrast (PDF), colour palette, size and shape |
| AI visual review | OpenRouter | Logo, layout, imagery, client feedback, spelling, text inside images |

Without the AI layer the app says which areas were not checked and never reports "Ready for Client Review".

The AI cannot invent rules: rule IDs it returns are verified, anything without a rule is labelled a reviewer suggestion, and unapproved or advisory rules never rank above "suggestion".

## Tech stack

- **Frontend:** React 18 + Vite 6 + Tailwind CSS
- **Backend:** FastAPI (Python 3.11+)
- **Database:** Self-hosted PostgreSQL (`DATABASE_URL`, with automatic local JSON fallback when unset)
- **AI model:** OpenRouter (`OPENROUTER_API_KEY`)
- **Automation:** Celery + Redis (`CELERY_BROKER_URL`, with in-process thread fallback when unset)
- **Auth:** Google Sign-In OAuth 2.0 (`GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`)
- **Hosting:** Docker + nginx (`Dockerfile`, `docker-compose.yml`, `deploy/nginx.conf`)

## Run it (Docker / td-server)

1. Copy `.env.example` to `.env` and fill in `OPENROUTER_API_KEY`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, and `SESSION_SECRET`.
2. Start PostgreSQL, Redis, FastAPI, Celery worker/beat, and nginx:

```
docker compose up --build -d
```

## Run it locally

Needs Python 3.11+ and Node 18+.

1. Add at least one client folder under `knowledge/clients/` (see [knowledge/README.md](knowledge/README.md)). It is not included in this repository.
2. Copy `.env.example` to `.env` (`copy` on Windows, `cp` elsewhere) and add your `OPENROUTER_API_KEY`.
3. On Windows, double-click `run.bat`. Or:

```
pip install -r requirements.txt
cd web && npm install && npm run build && cd ..
python server.py              # http://127.0.0.1:8000
```

## Settings (`.env`)

| Name | Needed | Purpose |
|---|---|---|
| `OPENROUTER_API_KEY` | For AI visual review | Your OpenRouter key |
| `OPENROUTER_MODEL` | No | Model to use. Default `anthropic/claude-sonnet-5.5` |
| `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY` | No | Copy of knowledge and reviews. Server side only |
| `APP_ACCESS_CODE` | When shared on a network | Code users enter to open the app |
| `MAX_UPLOAD_MB` | No | Upload limit, default 25 |

## Project layout

```
server.py        web server and API (FastAPI)
agent/           knowledge loading, checks, AI review, reports, chat
web/             chat screen (React, Vite)
knowledge/       rules per client (records stay local)
scripts/         copy knowledge to Supabase
supabase/        database tables
tests/           automated tests
```

## Current status

The measured checks, chat, reports and version comparison are covered by tests. The AI visual review and the Supabase copy have not yet been tried against the live services.

## Files you can review

PNG, JPG, WEBP, PDF and PPTX, up to 25 MB. PowerPoint is checked for text and fonts only; export to PDF for a visual review. Video is not supported.

## Security and privacy

- Keys are read from `.env` only, which git ignores.
- The server answers only on this computer unless `APP_ACCESS_CODE` is set.
- Uploads are validated, and the original file is saved read-only and never edited.
- Each client's knowledge and reviews are kept in separate folders.
- With the AI layer on, the creative, its caption, the applicable rules and the logo files are sent to OpenRouter.

## Supabase (optional)

Run `supabase/schema.sql`, add the two Supabase values to `.env`, then:

```
python scripts/push_knowledge.py <client-folder> --dry-run
python scripts/push_knowledge.py <client-folder>
```

Reviews are then also copied to Supabase. The app still reads rules from the local files.

## Tests

```
python -m unittest discover tests
```

Tests use a made-up client, so no real client data is needed.

## What is not in this repository

Client knowledge records, source documents, creatives and presentations are confidential and excluded by `.gitignore`.
