ALTER TABLE works ADD COLUMN source_entity_id uuid UNIQUE REFERENCES source_entities(id);
ALTER TABLE works ADD COLUMN first_publish_date text;
ALTER TABLE work_titles ADD COLUMN normalized_title text;
CREATE INDEX work_titles_normalized_idx ON work_titles (normalized_title);
CREATE UNIQUE INDEX dataset_snapshots_source_sha_idx ON dataset_snapshots(source,sha256);

CREATE UNIQUE INDEX work_titles_identity_idx ON work_titles(work_id,title,title_type);
