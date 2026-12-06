## Contributing

Contributions that improve source fidelity, reproducibility, accessibility, or research methods are welcome. Open an issue to discuss substantial changes, or submit a pull request with a focused description of the change and its validation.

### Development workflow

1. Fork and clone the repository, then create a topic branch.
2. Install the tools listed in the README, run `make doctor`, and use the lockfiles for dependencies.
3. Keep downloaded source records and secrets out of commits. The starter ingester is network-enabled but byte-limited.
4. Add or update tests for behavior changes. Mark synthetic records as test fixtures.
5. Run `make test`, `make lint`, and `make build` before opening a pull request.

### Research and data guidelines

- Preserve source identifiers and evidence for derived relationships.
- Keep uncertain translations, identities, dates, and credits unresolved until supported.
- Do not treat catalog coverage as representative of all publishing or translation activity.
- Check source terms before sharing acquired records. Metadata availability does not grant rights to book text, translations, or cover images.
- Do not add large datasets, private credentials, generated model caches, or database files to version control.

Include reproduction steps and a small synthetic fixture or non-sensitive source identifier when reporting a data-processing issue. Verify redistribution rights before sharing acquired records. Do not attach copyrighted source text or secrets to an issue.
