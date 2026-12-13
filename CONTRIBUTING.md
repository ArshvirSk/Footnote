# Contributing to Footnote

Thank you for your interest in contributing to Footnote.

## License Agreement

Footnote is licensed under the **GNU Affero General Public License v3.0 (AGPL-3.0)** (see [LICENSE](LICENSE)).

By submitting a pull request, patch, commit, or other contribution to this repository, you agree that your contribution will be licensed under the **same AGPL-3.0 license** (`GNU Affero General Public License v3.0`), and that you have the right to license your work under those terms.

## Pre-Commit & Secret Scanning

Before committing, install and enable the local `gitleaks` pre-commit hook so secrets or private client data are blocked before reaching git history:

```bash
pip install pre-commit
pre-commit install
```

Never commit `.env` files, real API keys, live database URLs, or real client data in seeds, tests, eval fixtures, or screenshots. Use `CHANGE_ME_*` placeholders and `*.example` domains for test/demo data.
