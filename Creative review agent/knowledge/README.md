# Knowledge Repository

Client requirements for creative review. The review agent reads from here.

## Layout

```
knowledge/
  clients/<client>/
    client.yaml
    sources.yaml          register of source documents
    sources/              original documents      (local only, not in git)
    references.yaml       register of example collateral
    references/           collateral files        (local only, not in git)
    open-questions.yaml   conflicts and missing information
    records/
      brand.yaml          official brand rules
      feedback.yaml       client feedback
      naming.yaml         naming dictionary
      requirements.yaml   collected, not yet approved
      internal.yaml       team discussion
      external.yaml       competitors, LinkedIn, accessibility
      website.yaml        official website
```

## Account settings (`client.yaml`)

| Field | Purpose |
|---|---|
| `client_id` | Permanent account ID. Unique. Records with another account's `client_id` are ignored |
| `name` | Shown in the account list |
| `status` | `active`, or anything else to hide and block the account |
| `website` | For reference |
| `logo` | PNG, JPG or WEBP inside this folder |
| `theme` | Optional screen colours (`#RRGGBB`), fonts and corner `radius`, taken from the client’s brand rules or website. Keys: see `THEME_COLOURS` in `agent/accounts.py` |
| `logo_backdrop` | Optional colour placed behind white logo artwork for the AI review |
| `instructions` | Optional extra guidance for the AI. Text or a list. Never overrides the rules |

An account is **connected** once it has at least one approved `official_brand_rule` or `client_feedback` record.
Use `python scripts/manage_account.py` to add or change accounts.

## Records

IDs are `<CLIENT>-<TYPE>-<number>`. Never reuse or renumber an ID.

| Type | Meaning |
|---|---|
| BRD | Official brand rule |
| FDB | Client feedback |
| NAM | Naming dictionary |
| REQ | Collected requirement |
| INT | Internal discussion |
| LI, ACC, COMP | LinkedIn, accessibility, competitor |
| WEB | Official website |

Each file has a `defaults` block. A record inherits every field there unless it sets its own.

## Authority

| `authority` | Highest severity a finding may use | Report it as |
|---|---|---|
| `official_brand_rule` | the record's own | Guideline violation |
| `client_feedback` | the record's own | Client feedback |
| `official_website` | suggestion | Differs from website |
| `pending_verification` | suggestion | Needs verification |
| `internal_discussion` | suggestion | Team note |
| `external_advice` | suggestion | Recommendation |

A record with `approval_status: pending` is capped at suggestion, whatever its authority.
An approved client preference is recorded as `client_feedback` with `approval_status: approved`.

## Using the records

1. Load one client folder only.
2. Keep records that are `active` and whose `creative_types` and `platforms` match the creative (`all` matches everything).
3. Respect `scope`, `validity` and `verification` where present.
4. If an open question lists a record in `affects`, show the question with the finding.
5. Every finding cites the record ID and its source.

## Updating

- Change a rule: copy the old record to `history/<ID>-v<version>.yaml`, then edit it, raise `version` and set `last_updated`.
- Retire a rule: set `active: false`. Do not delete it.
- New document: add it to `sources.yaml` with a new file name. Do not overwrite the old file.
- Answer a question: fill `answer`, `answered_by`, `answered_on`, set `status: resolved`, then update the affected records.
- New client: add `clients/<name>/` with the same files and its own ID prefix.

## Confidentiality

Client folders can hold confidential material. `clients/` is excluded from git; keep it that way in any
public repository.

## Rules edited in the app

Before each new creative the app shows the rules and lets the team edit or add to them. Changes are saved in
`clients/<slug>/edits.yaml`, which overrides the records without rewriting them and keeps the earlier wording.
A record with `check: gradient`, `borders` or `size` is also measured from the file, using what its wording says.

## People

`records/people.yaml` lists people who may be named or shown in creatives, with their LinkedIn profile. A record with
`check: person` is never passed automatically: the app cannot read a profile or recognise a face, so a creative that
names or shows a person always asks for a person to compare the name, job title and photo with the profile. People
named on a creative who are not listed are reported too. Profile links and names are never sent to the AI model.
