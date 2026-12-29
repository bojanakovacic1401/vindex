# VINDEX — Stage 7: Contextual review and local release preparation

This incremental package extends the previous five implementation packages.
It takes the estimated **local MVP implementation from 70% to 95%**. This
percentage is a planning estimate, not measured code completeness or a
claim of production readiness. Keep the original files, Git history and
database. Commit or back up prior edits before applying this overlay.

## What changed

- Structural retrieval: verified Python AST module/function/class line
  ranges, exact rule guidance, and related test-file metadata when available.
  Evidence is scoped to a scan and file/blob; raw source, identifiers,
  literal values, secrets and comments are not stored as retrieval chunks.
  A bounded BM25-style ranking selects relevant metadata and guidance.
- Findings: contextual explanations with cited evidence and suggested
  verification tests, available without an external AI service.
  Optional local Ollama generation can rephrase the same sanitized context.
  No automatic source modifications, execution of reviewed code, paid AI
  API, external embeddings, or vector database are required.
- Review workflow: manual open/accepted/dismissed/resolved status, review
  notes and append-only decision history through the API. The update checks
  the expected status; manual labels are not automated proof of a fix.
- Repository analytics: latest reviewable snapshot per PR, severity/status
  counts, rule/file concentrations, coverage, activity by observed day.
  Compare finding counts between two snapshots of the same PR. A decreased
  count is not proof of defect resolution; partial scans have warnings.
- Optional local workspace bearer key, held only in browser memory. Reload
  or lock to clear it. This is not multi-user OAuth, RBAC or tenant isolation.
- Migration 0005 adds contextual evidence and review history tables. Scan
  configuration includes the new context schema version, so a new scan
  can populate evidence without modifying the ML feature format.
  Older scans still show available finding metadata and guidance.
- CI workflow and optional local API/web container configuration.

## 1. Apply the overlay

Extract into the existing Vindex root, not a nested Vindex folder.
The archive includes only changed/new files. Do not remove your existing
.git, .env, PostgreSQL volumes, or model artifacts. Stop the existing API
and frontend before replacing files. Merge any local modifications to
replaced files rather than blindly overriding them.

## 2. Start locally (PowerShell, Vindex root)

```powershell
cd "C:\Users\sleep\OneDrive\Radna površina\vindex"
docker compose --env-file .env -f infra/docker-compose.yml -f infra/docker-compose.worker.yml up -d postgres redis
docker compose --env-file .env -f infra/docker-compose.yml -f infra/docker-compose.worker.yml ps
# Once PostgreSQL and Redis are healthy:
.\.venv\Scripts\python.exe -m pip install -r apps/api/requirements.txt
.\.venv\Scripts\python.exe -m alembic upgrade head
docker compose --env-file .env -f infra/docker-compose.yml -f infra/docker-compose.worker.yml up -d --build worker
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir apps/api --reload
```

For the optional access gate, set the key in the API terminal **before**
starting Uvicorn:

```powershell
$env:VINDEX_ACCESS_KEY = [guid]::NewGuid().ToString("N") + [guid]::NewGuid().ToString("N")
# View your key locally only, to enter it into the dashboard:
$env:VINDEX_ACCESS_KEY
```

Do not commit the key to Git. If unset, Vindex runs locally without the
gate, as in the preceding stage. An empty value disables the gate. Keep
both servers on loopback even when the gate is active.

Frontend, in a separate terminal:

```powershell
cd "C:\Users\sleep\OneDrive\Radna površina\vindex\apps\web"
npm ci
npm run dev
```

Open http://127.0.0.1:5173. API documentation is at
http://127.0.0.1:8000/docs. When the optional gate is active, authorize
Swagger using the configured bearer key.

## 3. Optional local LLM

The default explanation engine is offline and deterministic. If Ollama
is already installed and running at its local default address and a model
is available, before starting the native API you may set:

```powershell
$env:RAG_ENABLE_OLLAMA = "true"
$env:RAG_OLLAMA_MODEL = "qwen2.5:3b"
```

Use an installed local model name. The adapter only contacts the loopback
Ollama endpoint. It sends structural metadata and curated guidance, not raw
repository source, paths, secrets, or user notes; model output is advisory,
not verified reasoning. The deterministic explanation is retained when
the local provider is unavailable or returns invalid output. The optional
provider is tested with a simulated response, not a real model server.
The container overlay intentionally disables this integration by default.

## 4. Optional container-only local stack

Requires the original database compose file from your setup and existing
.env with POSTGRES_USER, POSTGRES_PASSWORD and POSTGRES_DB. Docker image
builds and the live PostgreSQL/Redis stack have not been run in the test
environment. Start with the native workflow above if you encounter issues.
The optional web port is 8080 and binds to loopback only.

```powershell
docker compose --env-file .env -f infra/docker-compose.yml -f infra/docker-compose.worker.yml -f infra/docker-compose.web.yml up -d postgres redis
# Wait until dependencies are healthy.
docker compose --env-file .env -f infra/docker-compose.yml -f infra/docker-compose.worker.yml -f infra/docker-compose.web.yml run --rm --build api python -m alembic upgrade head
docker compose --env-file .env -f infra/docker-compose.yml -f infra/docker-compose.worker.yml -f infra/docker-compose.web.yml up -d --build api worker web
```

Open http://127.0.0.1:8080. If using a local demonstration model, set
VINDEX_MODEL_FILE=demo-model.json and ML_ALLOW_DEMO_MODEL=true in the
compose environment; never promote synthetic metrics to real evidence.
Do not publicly expose the stack.

## 5. Tests

Run from the repo root:

```powershell
.\.venv\Scripts\python.exe -m pytest apps/api/tests -q
cd apps/web
npm ci
npm run build
npx playwright install chromium
npm run test:browser
```

The browser fixture starts a temporary SQLite backend with simulated GitHub
and queue; it runs real analysis, real API requests and a synthetic demo
model. It does not access your live database or call GitHub. CI workflow
runs backend tests and the TypeScript/Vite build; the browser test can
also be run locally. Real service checks remain part of release validation.

## 6. Remaining work

The last estimated 5% of this local MVP includes testing with actual
public GitHub PRs and real Postgres/Redis worker, reviewing and documenting
the model/data limitations, polish, demo walkthrough and a portfolio-level
README. Full GitHub App/OAuth/private repository authorization, RBAC,
production hosting/security controls, reliable real labelled training data,
calibrated predictive quality, and full-source embedding retrieval are
separate expansion work, not claims made by this local release.
