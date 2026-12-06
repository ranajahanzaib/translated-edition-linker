ALTER TABLE editions ADD COLUMN source_work_id uuid REFERENCES works(id);
CREATE TABLE languages (code text PRIMARY KEY, created_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE edition_languages (edition_id uuid NOT NULL REFERENCES editions(id), language_code text NOT NULL REFERENCES languages(code), PRIMARY KEY(edition_id,language_code));
CREATE UNIQUE INDEX contributor_credit_identity_idx ON contributor_credits(edition_id,name_as_recorded,role);
