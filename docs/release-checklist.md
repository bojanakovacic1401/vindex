# Release checklist and local integration validation

## Applying the final incremental ZIP

Keep your Git history, `.env`, dependencies, local model artifacts and data.
Commit/back up your existing changes. Extract directly into the project root
and merge any edited files. Do not overwrite an existing compose or .env
configuration with the examples. The final patch includes
`.gitignore.example`, which you should merge into your root ignore rules.
If no root .gitignore exists, copy the example as .gitignore.
The complete fresh-checkout archive already includes the example ignore rules
and database compose template under their usual names.

## Verified in the authoring environment

- 117 pytest tests, including schema round-trip, incremental preservation,
  offline PostgreSQL DDL, analyzer, mocked provider, worker/queue behavior,
  offline ML, review history, access gate, analytics and mocked Ollama HTTP.
- TypeScript and Vite production build.
- Playwright desktop/mobile end-to-end with migrated SQLite, intercepted
  GitHub transport, in-process queue and synthetic model.
- ZIP overlay consistency.
- No real Ollama inference or actual PostgreSQL/Redis/GitHub connection was
  tested in the authoring environment. GitHub Actions definitions are included,
  not claimed as remotely executed. One Starlette/httpx deprecation warning.

## Validate your local real services

After starting the real stack according to the README, from the repo root:

```powershell
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m alembic check
.\.venv\Scripts\python.exe scripts/smoke_live.py
```

For the docker-only web setup use `--url http://127.0.0.1:8080`.
The checker reads health/database/queue/dashboard only without a PR.
If the bearer gate is active, set the local VINDEX_ACCESS_KEY environment
variable or enter the prompt. The checker rejects a fixture workspace
unless explicitly invoked with `--allow-demo`.

To verify a real scan, explicitly choose a public repo you are authorized
to review and an existing, recent small Python PR (number from GitHub):

```powershell
.\.venv\Scripts\python.exe scripts/smoke_live.py --repository "https://github.com/OWNER/REPO" --pr-number 123 --max-python-files 10
```

Replace the example owner, repo and number. This imports/syncs repository data
and submits a scan in your local Vindex database. It polls the scan, reads
the export, verifies at least one analyzed Python file and retrieves an
explanation if present. It does not delete anything. A reused snapshot may
not exercise the worker; use a new eligible PR/configuration to verify actual
worker processing. Partial coverage is reported. A no-finding scan cannot
demonstrate the explanation path. GitHub rate limits may require trying later.

## Optional real Ollama verification

Start an installed local Ollama model and configure the native API with
RAG_ENABLE_OLLAMA=true and RAG_OLLAMA_MODEL set to the locally installed
model name. Restart the API and repeat the PR check with `--ollama`.
The checker requires actual local-model generation and will not report an
offline fallback as a model success. Do not send raw repository source to
the model. The Docker-only API overlay currently disables Ollama.

## Manual checklist before sharing

- [ ] Real PostgreSQL upgrade reaches revision 0005 and alembic check passes.
- [ ] Real Redis worker completes a new public Python PR scan and exports a report.
- [ ] Manually inspect coverage, finding accuracy, and an explanation on authorized code.
- [ ] Optional local model returns valid cited output (or leave disabled).
- [ ] Check review status changes, history, compare and report UI.
- [ ] Verify no .env, keys, credentials, private notes, model data, venvs or node_modules
      in the staged Git changes.
- [ ] Choose a project license if publishing as open source and respect dependencies' licenses.
- [ ] Verify CI status on GitHub after pushing.
- [ ] Record a demo with provenance clearly visible.

These deployment-specific checks must be completed in the actual target
environment. The project completes the intended local MVP implementation,
not a public production deployment or a validated vulnerability detector.
