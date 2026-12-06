# Limitations

- The operational real-data corpus is a bounded Open Library starter selection, not a global corpus.
- The targeted Wikidata extractor is optional and its results are not integrated into the current classifier. The query service may throttle requests; extraction failures are recorded and must not be treated as empty results.
- Open Library work groupings can contain unrelated or inconsistently titled editions.
- Expression identities are created only when a local reviewer accepts a candidate. Original expressions, intermediate translation paths, and uncertain edition assignments remain unresolved; reviewer grouping is not independent source corroboration.
- Translation candidates are unreviewed leads; there are no confirmed translation edges in the starter graph.
- The language summary counts edition records by catalog language code. A separate language-pair view uses only records with both `translated_from` and target language fields; those are source-declared candidates, not confirmed translation flows. It returns at most 25 example edition records per pair while retaining full pair counts.
- The publication timeline shows source-recorded edition dates, not verified original or translation milestones; year-only and approximate values retain their source precision.
- Work comparison reports source edition metadata, exact shared language codes, and repeated recorded credit strings; it does not infer shared translator identity, translation overlap, or publication delay.
- There is no reviewed benchmark, validated confidence score, or claim of attribution coverage.
- PostgreSQL integration behavior requires an active local PostgreSQL service and has not been runtime-validated.
- The local review workflow supports token-protected append-only decisions but has no individual accounts, collaboration controls, or signature verification. Production hosting, full-corpus and analytical exports, and broad responsive/accessibility audits remain unimplemented. Edition metadata exports are limited to 5,000 matching records per request.

Results should be described as observations in the specific indexed records and snapshot. No dataset-size expansion is required to build or validate the application.
