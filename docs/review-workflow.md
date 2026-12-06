# Local review workflow

The review queue lists unique exact-title candidates derived from edition `translation_of` fields. The source assertion and catalog work association are shown as evidence references; neither is treated as independent corroboration. Review decisions are separate from the source snapshot and do not modify normalized records. An `accept` decision records an expression UUID. By default it creates a new expression; the reviewer may choose an existing expression only when its target work and exact language-code set match. The graph then represents the assignment with `EDITION_OF` and `EXPRESSION_OF` edges. The accepted source assertion remains a reviewed candidate and is not itself a `TRANSLATION_OF` edge.

## Start the review-enabled API

Create a local bearer token and configure an append-only decisions file before starting the API:

```sh
export REVIEW_API_TOKEN="$(openssl rand -hex 32)"
export REVIEW_DECISIONS_JSONL=data/processed/reviews.jsonl
make api
```

Open `/reviews` in the web app and enter the token. The page keeps it in memory for the current session and sends it only in the `Authorization: Bearer` header. The API does not return or log the token. Decision history files are created with owner-only permissions.

## Review actions

`GET /api/v1/reviews?status=open` returns the open queue. Use `status=reviewed` or `status=all` to inspect previous decisions. Results support `limit` values up to 500 and `offset` values up to 10,000; responses include the total, next offset, and source snapshot identifier. The web interface displays 200 candidates per page.

`POST /api/v1/reviews/{candidate_id}/decision` requires the configured bearer token and a JSON body containing an action and a rationale of at least five characters. Supported actions are `accept`, `reject`, `reclassify`, `keep_separate`, and `mark_unresolved`. A reclassification also requires a relationship label such as `revision`, `reprint`, `adaptation`, or `ordinary_edition`. The API accepts no arbitrary evidence text as verified evidence; the rationale records the reviewer’s explanation.

`GET /api/v1/expressions` lists expression groups created by current accepted decisions; `work_id` can filter the list. Each decision is appended as a new JSONL record, so subsequent decisions supersede the displayed state without deleting prior history. Reviewer identity is recorded only as `authenticated_local_reviewer`; the current local workflow does not provide individual accounts, collaboration controls, or audit-signature verification. It is intended for a trusted local session, not a public deployment. A missing token or storage path disables decision writes. Accepting a candidate records a human decision; it does not add independent source corroboration or a calibrated confidence score.
