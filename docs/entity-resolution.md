# Entity resolution

The implemented baseline normalizes Unicode titles and uses exact normalized title agreement to resolve configured starter candidates. It avoids fuzzy all-pairs matching. Source identifiers remain attached to records. This is a bounded ingestion selection rule, not a general work-identity model.

The project does not yet accept automatic cross-source identity matches, merge people, or produce calibrated match probabilities. Similar names or translated titles must not be treated as identity evidence by themselves. Future match decisions should retain feature-level explanations, source references, contradiction flags, and a review status separate from confidence.

An Open Library edition ID and a work ID have different entity granularity and must never be merged solely because their identifiers are related.
