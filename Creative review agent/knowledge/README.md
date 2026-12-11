# Knowledge Repository

Client requirements for creative review. The review agent (not built yet) reads from here.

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

## Not yet done

- No visual review of the collateral (logo guide reviewed).
- No competitor post images reviewed.
- No research on organic LinkedIn or wider industry best practice.
- Not loaded into a database.

## Confidentiality

The transcript names partnerships that may not be public. Keep `sources/` and `references/` out of git,
and check who can see the git repository before committing the records.
