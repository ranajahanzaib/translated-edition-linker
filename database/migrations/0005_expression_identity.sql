ALTER TABLE expressions
    ADD COLUMN expression_type text NOT NULL DEFAULT 'unresolved'
        CHECK (expression_type IN ('original', 'translation', 'revision', 'adaptation', 'other', 'unresolved')),
    ADD COLUMN review_status text NOT NULL DEFAULT 'unresolved'
        CHECK (review_status IN ('unresolved', 'provisional', 'reviewed')),
    ADD COLUMN language_codes jsonb NOT NULL DEFAULT '[]',
    ADD COLUMN source_expression_id uuid REFERENCES expressions(id),
    ADD CONSTRAINT expressions_not_self_referential CHECK (source_expression_id IS NULL OR source_expression_id <> id);

CREATE TABLE edition_expression_candidates (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    edition_id uuid NOT NULL REFERENCES editions(id) ON DELETE CASCADE,
    expression_id uuid REFERENCES expressions(id),
    snapshot_id uuid NOT NULL REFERENCES dataset_snapshots(id),
    status text NOT NULL CHECK (status IN ('unresolved', 'provisional', 'reviewed', 'rejected')),
    target_language_codes jsonb NOT NULL DEFAULT '[]',
    evidence jsonb NOT NULL DEFAULT '{}',
    methodology_version text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (edition_id, snapshot_id, expression_id)
);

CREATE UNIQUE INDEX edition_expression_unresolved_idx
    ON edition_expression_candidates(edition_id, snapshot_id)
    WHERE expression_id IS NULL;

CREATE INDEX edition_expression_snapshot_status_idx
    ON edition_expression_candidates(snapshot_id, status);

CREATE INDEX expressions_work_language_idx
    ON expressions(work_id, language_code, expression_type, review_status);
