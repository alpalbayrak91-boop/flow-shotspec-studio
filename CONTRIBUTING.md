# Contributing to flow-shotspec-studio

Thank you for your interest in contributing to `flow-shotspec-studio`, a
zero-dependency open-source ShotSpec validator, model migrator, and
video pre-production studio.

## Ways to Contribute

- Report schema validation, migrator, or UI issues via `.github/ISSUE_TEMPLATE/`.
- Propose additional ShotSpec schema checks, export templates, or test vectors.
- Improve accessibility, documentation, or static release verification.

## Development Workflow

1. Fork the repository and create a focused branch from `main`.
2. Keep pull requests scoped to one logical change.
3. Run the local Python test suite before opening a PR:

```bash
python3 -O -m unittest discover -s . -p "test_*.py" -v
```

4. Keep all code zero-dependency (Python 3 standard library only for core tools)
   and verify `LICENSE` (MIT) remains intact.

## Code of Conduct

Participation is governed by our [Code of Conduct](CODE_OF_CONDUCT.md).
