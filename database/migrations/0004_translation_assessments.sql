CREATE TABLE classification_results (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    edition_id uuid NOT NULL REFERENCES editions(id) ON DELETE CASCADE,
    snapshot_id uuid NOT NULL REFERENCES dataset_snapshots(id),
    result_label text NOT NULL,
    heuristic_score smallint NOT NULL CHECK (heuristic_score BETWEEN 0 AND 100),
    confidence_category text NOT NULL,
    review_status text NOT NULL CHECK (review_status IN ('unreviewed', 'needs_review')),
    methodology_version text NOT NULL,
    assessment jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (edition_id, snapshot_id, methodology_version)
);

CREATE INDEX classification_results_snapshot_label_idx
    ON classification_results(snapshot_id, result_label, review_status);
