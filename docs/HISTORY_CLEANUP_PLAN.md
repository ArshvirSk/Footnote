# Git History Cleanup Plan (Awaiting Explicit Approval)

> [!CAUTION]
> **DO NOT EXECUTE** `git filter-repo` or `git push --force` without explicit owner confirmation.
> A full bare mirror backup has already been created at `..\Footnote-mirror-backup.git`
> prior to any cleanup.

---

## 1. Summary of History Scan Findings (All 83 Commits / 96,156 Patch Lines)

| Category | Finding | Commits / Paths | Action Recommended |
| --- | --- | --- | --- |
| Real Secrets | **None found** (`0` API keys, PEM keys, or live Neon URIs) | None | No secret leak found in history; still rotate if you ever pasted live keys elsewhere. |
| Client Data (`<redacted-client-brand>` / `<redacted-client-slug>`) | Brand name, variant, and domain placeholder/reference in docs/tests/evals | `1cc5698075` (`BrandProfileForm.tsx`, `docs/REALITY_CHECK.md`, `packages/evals/golden_set.json`, `services/workers/app/parser.py`, `services/workers/tests/test_judge.py`) | Replace in history with fictional `Northwind Advisory` / `sampleclient` using `git filter-repo --replace-text`. |
| Dev Default Passwords | Hardcoded `<redacted-wp-dev-password>` / `<redacted-wp-root-password>` / `postgres` in `docker-compose.yml` & `.env.example` | `375dc047e3`, `eb190e75d7` | Rewrite in history (`CHANGE_ME_WP_DEV_PASSWORD`, `CHANGE_ME_WP_ROOT_PASSWORD`); fixed in current `HEAD` with `CHANGE_ME_*` placeholders. |
| Test/Demo Emails | `<redacted-seed-email>` (`db/seed.sql`), placeholder `USER:PASSWORD@ep-xxxx...` (`.env.example`) | `375dc047e3`, `1cc5698075` | Rewrite (`<redacted-seed-email>` → `admin@acmecorp.example`); `HEAD` already fixed. |

---

## 2. Exact `git filter-repo` Plan (After Owner Approval)

### Step A — Verify the Backup Mirror
```bash
git clone --mirror https://github.com/ArshvirSk/Footnote.git ..\Footnote-mirror-backup.git
# Already created from local repo at ..\Footnote-mirror-backup.git
```

### Step B — Prepare Replacement Rules (`scratch/filter-replacements.txt`)
Create a temporary replacement file outside the tracked repo (do not commit it):

```text
<redacted-client-brand>==>Northwind Advisory
<redacted-client-pascal>==>NorthwindAdvisory
<redacted-client-domain>==>sampleclient.example
<redacted-client-slug>==>sampleclient
<redacted-wp-root-password>==>CHANGE_ME_WP_ROOT_PASSWORD
<redacted-wp-dev-password>==>CHANGE_ME_WP_DEV_PASSWORD
<redacted-seed-email>==>admin@acmecorp.example
```

*(Longest strings must appear first; standalone initials and hyphenated brand forms are also scrubbed via explicit regex rules after reviewing every historical hit to ensure no unrelated technical terms are altered.)*

### Step C — Rewrite History on a Fresh Clone
`git-filter-repo` is installed (`C:\Users\arshv\AppData\Local\hermes\hermes-agent\venv\Scripts\git-filter-repo.exe` — run on a fresh clone to protect your main working copy):

```bash
git clone --no-local . ..\Footnote-rewrite-staging
cd ..\Footnote-rewrite-staging
git-filter-repo --replace-text ..\Footnote\scratch\filter-replacements.txt
```

Verify zero occurrences remain in the rewritten history:
```bash
git log --all -S "<redacted-client-slug>" --oneline
git log --all -S "<redacted-client-brand>" --oneline
git log --all -S "<redacted-wp-dev-password>" --oneline
```

---

## 3. Force-Push Steps (Destructive — Owner Approval Required)

1. Temporarily ensure branch protection on `main` allows force-push (if enabled on GitHub).
2. Re-attach `origin` in the rewritten clone and force-push all branches and tags:
   ```bash
   git remote add origin https://github.com/ArshvirSk/Footnote.git
   git push --force --all origin
   git push --force --tags origin
   ```
3. Re-enable branch protection on `main`.

---

## 4. Mandatory Post-Rewrite Actions

1. **Rotate any real secrets first:** Although the history scan found **zero** real API keys or live DB credentials committed in git, best practice if a repository was ever public during development is to verify and rotate:
   - Neon database password
   - `SUPABASE_JWT_SECRET`, `ENCRYPTION_KEY`, `EDGE_SERVICE_TOKEN`
   - Any LLM provider keys (`OPENAI_API_KEY`, `GEMINI_API_KEY`, etc.)
2. **All collaborators must re-clone:** Any developer or CI runner with an existing clone must delete it and run a fresh `git clone` (`git pull --rebase` will create duplicate/conflicted merge history against rewritten SHAs).
3. **Purge GitHub cached views and fork network references:** GitHub caches commits, pull-request diffs, and fork network objects by SHA even after a force-push. Submit a GitHub Support ticket at **https://support.github.com** → *Remove sensitive data* requesting garbage-collection / cache purge for `github.com/ArshvirSk/Footnote` old commit SHAs, or switch the repository to **Private** in **Settings → Danger Zone → Change repository visibility**.
