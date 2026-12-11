# Creative Review Agent

Reviews marketing creatives against a client's own brand rules and feedback before they are shared with the client.

## Status

| Part | Status |
|---|---|
| Knowledge repository (structured rules per client) | Built, kept locally |
| Supabase storage for knowledge | Planned |
| Review agent | Not started |

## How it will work

1. **Upload** a creative and pick its type and platform.
2. **Retrieve** only the rules that apply to that client and creative type.
3. **Check** brand, layout, spelling and approved names.
4. **Report** numbered issues, each with its source, severity and fix.
5. **Status:** Ready for Client Review, Needs Improvements, or Major Corrections Required.

The agent supports a human reviewer. It does not guarantee client approval.

## Planned stack

Python, FastAPI, OpenRouter (vision model), Supabase (PostgreSQL, pgvector, Storage).

## Setup

```
cp .env.example .env
```

Fill in your own keys in `.env`. There is no application code to run yet.

## What is not in this repository

Client knowledge records, source documents, creatives and presentations are confidential and are excluded by `.gitignore`. Keys and credentials are never committed.

## Knowledge record types

Official Brand Rule, Client Feedback, Approved Client Preference, Competitor Reference, Industry Best Practice, Internal Discussion, Pending Verification.

Rules are never invented, conflicts between sources are flagged, and old versions are kept when a rule changes.
