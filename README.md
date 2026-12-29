# Vindex

**Explainable code review intelligence for public GitHub pull requests.**

Vindex is a local-first software engineering workspace that combines asynchronous Python static analysis, machine-learning review prioritization, evidence-grounded explanations and human review in a single dashboard.

Inspect real code changes, understand the coverage and evidence behind findings, and maintain a traceable review workflow — without executing repository code or depending on a paid AI API.

[Live workspace](#live-workspace) · [Features](#what-it-does) · [Architecture](#architecture) · [Setup](#run-locally) · [Machine learning](#machine-learning) · [Testing](#testing) · [Project status](#implementation-status)

## Live workspace

![Vindex overview showing connected GitHub projects, imported pull requests, completed scan, findings, and model status](docs/screenshots/live-overview.webp)

**Local workspace capture — December 29, 2026.**

| Connected repositories | Imported PRs | Completed scans | Observed analysis coverage | Findings |
|:---:|:---:|:---:|:---:|:---:|
| 2 | 40 | 1 | 5/5 files (100%) | 4 medium |

The captured review is PR **#58** in `0x0funky/agent-sprite-forge`. All five reported files were analyzed and four medium-severity maintainability findings were recorded; each corresponds to rule `PY-004`, a static complexity heuristic. These are review candidates, not independently confirmed defects.

The screenshots are from the project's actual local workspace, not the synthetic demonstration fixture. **No ML model was active during this capture.** The static-analysis pipeline works independently of model training; the ML setup is described below.

## What it does

| Capability | Implementation |
|---|---|
| GitHub integration | Import public repositories; synchronize recent pull requests and record base/head commit SHAs. |
| Static analysis | Map added diff lines to verified Python blobs; report heuristic findings with rule, severity, path, line range and evidence reference. |
| Background scanning | Queue bounded Redis/RQ jobs, track lifecycle and progress, handle partial results, cancellation and failure/recovery states. |
| ML features | Persist versioned numerical change, coverage and analysis features for eligible scans. |
| Review prioritization | Train logistic regression offline, evaluate on repository-disjoint splits, and display advisory scores and signed feature contributions when a valid model is configured. |
| Contextual explanations | Retrieve structural metadata and curated rule guidance to provide cited explanations and suggested verification tests without requiring an LLM. |
| Human review | Manage manual finding decisions, notes, decision history and separate independent PR training labels. |
| Analytics | Aggregate repository findings, observed coverage and severity; compare same-PR scans. |
| Reports | Export JSON with the scan snapshot, analyzed files, findings, numerical features, label and available score. |

## Product tour

### 01 · Repository discovery and PR synchronization

<details>
<summary>View connected repositories</summary>

![Vindex repositories screen showing two connected public GitHub projects](docs/screenshots/live-repositories.webp)

</details>

The integration imports metadata from public GitHub repositories for read-only review. Pull requests can be synchronized, filtered and selected for analysis without cloning or modifying remote code.

![Pull requests listing, status, branches, file limit and scan controls](docs/screenshots/live-pull-requests.webp)

### 02 · Evidence-grounded findings

![Findings explorer showing four medium-severity complexity candidates with file and line evidence](docs/screenshots/live-findings.webp)

Each finding is linked to the observed file, changed function, line range, rule and verified blob reference. The explorer supports severity filters, opening the source on GitHub, requesting contextual explanations and recording manual review decisions. The captured screen shows the findings and explanation control; the explanation result is available on request.

### 03 · Review analytics

![Repository analytics showing one reviewed PR, five analyzed files, four open medium findings, rule frequency and affected files](docs/screenshots/live-analytics.webp)

Analytics summarizes the latest reviewable snapshot per PR, observed file coverage, review decisions and frequently triggered rules. Comparing scans of the same PR helps reviewers follow changes in finding counts; it does not automatically prove that a defect was fixed.

### 04 · Machine learning lab

ML Lab provides dataset collection, offline training and a model evaluation dashboard with the confusion matrix, baseline comparisons, holdout metrics and feature contributions when a trained artifact is available. The capture above demonstrates real static analysis with the model unconfigured. Train a local synthetic model to demonstrate the ML pipeline, or collect authorized independent review labels for a substantive experiment; neither requires Ollama.

## Architecture

```mermaid
flowchart TD
    UI[React / TypeScript dashboard] --> API[FastAPI]
    API --> DB[(PostgreSQL)]
    API --> GH[Public GitHub REST API]
    API --> RQ[(Redis / RQ queue)]
    RQ --> Worker[Python analysis worker]
    Worker --> GH
    Worker --> Analyzer[Verified blob + diff + AST]
    Analyzer --> DB
    DB --> RAG[Structural retrieval + rule guidance]
    DB --> Score[Local ML inference]
    Dataset[Independent labels + authorized features] --> Train[Offline scikit-learn training]
    Train --> Artifact[Versioned JSON model]
    Artifact --> Score
    RAG --> API
    Score --> API
```

**Request lifecycle:** import a public repo → sync a PR → pin the snapshot → enqueue a bounded analysis job → verify blobs and inspect changed Python lines → store results and features → retrieve explanations and, when a model is configured, compute an advisory review-priority score.

| Layer | Technologies |
|---|---|
| Backend | Python, FastAPI, Pydantic, HTTPX |
| Persistence | PostgreSQL, SQLAlchemy, Alembic |
| Background jobs | Redis, RQ with JSON serialization |
| Analysis | Python AST, diff parser, Git blob verification |
| ML | scikit-learn training, pure-Python inference, JSON artifacts |
| Retrieval | Structural metadata, original rule guidance, BM25-style ranking |
| Frontend | React, TypeScript, Vite, CSS, Lucide |
| Engineering | Docker Compose, pytest, Playwright, GitHub Actions |

### Repository structure

```text
apps/
  api/          FastAPI routes, domain services, models, migrations, worker, tests
  web/          React dashboard and browser tests
packages/
  analyzer/     Diff mapping and Python AST rules
  ml/           Feature schema, dataset validation, training, inference and CLI
  rag/          Structural chunks, guidance retrieval, optional local generation
data/ml/        Local dataset and model artifacts (not committed)
docs/           Architecture, walkthrough, live workspace screenshots and release checklist
infra/          PostgreSQL, Redis, worker, API and web container definitions
scripts/        Isolated demo and local integration verification
.github/        CI workflow
```

## Run locally

### Requirements

- Python **3.12** recommended (the tested Python version).
- Node.js **22.12+**; tested with Node 24.
- Docker Desktop / Docker Compose for the real PostgreSQL, Redis and worker stack.
- Internet access to the public GitHub REST API when importing real repositories.

**Ollama, external LLMs, OpenAI API keys and a GPU are not required.** The standard explanation path is deterministic and the ML model is a separate, lightweight supervised classifier.

The following commands are for Windows PowerShell, from the repository root. If you already have a working `.env`, database or Compose configuration, preserve it.

### 1. Prepare configuration and Python

```powershell
if (-not (Test-Path ".venv")) { py -3.12 -m venv .venv }
if (-not (Test-Path ".env")) { Copy-Item .env.example .env }
if (-not (Test-Path "infra/docker-compose.yml")) {
    Copy-Item infra/docker-compose.example.yml infra/docker-compose.yml
}

.\.venv\Scripts\python.exe -m pip install -r apps/api/requirements-ml.txt
```

The example configuration uses PostgreSQL on local port **5434** and Redis on **6380**. If your existing services use different ports, retain the corresponding existing environment values. The example database password is only for local development.

Set or confirm `RAG_ENABLE_OLLAMA=false` in `.env`. The default model path is `data/ml/model.json`; a missing ML artifact is allowed.

### 2. Start database and queue

```powershell
docker compose --env-file .env -f infra/docker-compose.yml -f infra/docker-compose.worker.yml up -d postgres redis

docker compose --env-file .env -f infra/docker-compose.yml -f infra/docker-compose.worker.yml ps
```

Wait until both services are healthy, then run the migrations and start the worker:

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic current

docker compose --env-file .env -f infra/docker-compose.yml -f infra/docker-compose.worker.yml up -d --build worker
```

Expected Alembic head: **0005**. Do not reset your database or stamp migrations to hide missing migration files.

### 3. Start FastAPI — terminal A

```powershell
$env:RAG_ENABLE_OLLAMA = "false"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir apps/api --reload
```

API and Swagger: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)

### 4. Start React — terminal B

```powershell
cd apps/web
npm.cmd ci
npm.cmd run dev
```

Dashboard: **[http://127.0.0.1:5173](http://127.0.0.1:5173)**

### 5. Perform the first review

1. Open **Repositories** and connect a public GitHub repository you are authorized to review.
2. Synchronize its pull requests.
3. Choose a small PR containing Python changes and start a scan.
4. Open the completed scan; check file coverage and skipped-file reasons.
5. Inspect findings, evidence, explanations and review decisions.
6. Download the JSON report if needed.

GitHub rate limits, unsupported languages, incomplete diffs and unavailable blobs can limit observed coverage. A partial scan is not a complete review.

### Isolated portfolio demo (no Docker or GitHub)

After the Python and npm dependencies are installed, stop any process occupying ports 18763 or 5176 and run from the project root:

```powershell
.\.venv\Scripts\python.exe scripts/run_demo.py
```

Open the address printed by the launcher (default `http://127.0.0.1:5176`) and use its generated session key. This mode uses actual analysis, API and UI code, but simulated GitHub responses, temporary SQLite, an in-process queue and synthetic ML data. It does not read the real workspace database.

## Machine learning

### Why does the UI show "Model not configured"?

Scanning and model inference are deliberately separate. The scan is finished when the worker has inspected its eligible files and persisted results. The review-priority score requires a compatible, locally trained JSON artifact. Models are not silently downloaded, fabricated or trained from unauthorized data.

The **Independent review label** is an optional human annotation for future training. It is not a scan error and is not needed for static analysis, findings, contextual explanation or report export.

The **training labels numerator/denominator** counts usable independent labels and eligible completed scans, not every connected PR. Uncertain labels are excluded from training.

### Option A — exercise the ML pipeline with synthetic data

Stop the API with Ctrl+C. From the project root, run these commands once. If the demo files already exist, reuse them or select fresh filenames.

```powershell
.\.venv\Scripts\python.exe -m packages.ml.cli demo --output data/ml/demo-dataset.json
.\.venv\Scripts\python.exe -m packages.ml.cli train --dataset data/ml/demo-dataset.json --output data/ml/demo-model.json --allow-demo

$env:ML_MODEL_PATH = "data/ml/demo-model.json"
$env:ML_ALLOW_DEMO_MODEL = "true"
$env:RAG_ENABLE_OLLAMA = "false"

.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir apps/api --reload
```

Refresh **ML Lab** or reopen an eligible completed scan. The app explicitly identifies synthetic model scores. These values demonstrate the pipeline only; do not use them to judge real PRs. No Ollama is involved.

To persist this demo choice for your local session setup, set `ML_MODEL_PATH=data/ml/demo-model.json` and `ML_ALLOW_DEMO_MODEL=true` in your private `.env`. Restore the default real-model path and disable demo mode for real experiments.

### Option B — build a real supervised learning experiment

1. Collect independently reviewed, eligible completed Python PR snapshots, with permission to use them.
2. Label each snapshot as `routine_review`, `review_advised` or `uncertain` in the scan detail. Do not treat the existing analyzer or model prediction as ground truth.
3. Collect at least **30 usable unique snapshots across 6 repository groups**, with both classes represented in train/validation/test; aim for substantially more than the minimum (50–100+ as an initial pilot). Public accessibility alone is not permission to build a dataset.
4. Export explicitly selected, authorized repositories using the numeric-feature export CLI. Replace all placeholder UUIDs and licensing text with actual values.

```powershell
.\.venv\Scripts\python.exe apps/api/export_ml_dataset.py `
  --repo-id "<UUID_1>" --repo-id "<UUID_2>" --repo-id "<UUID_3>" `
  --repo-id "<UUID_4>" --repo-id "<UUID_5>" --repo-id "<UUID_6>" `
  --authorized --license-note "<actual permission and license provenance>" `
  --output data/ml/dataset.json

.\.venv\Scripts\python.exe -m packages.ml.cli train --dataset data/ml/dataset.json --output data/ml/model.json
.\.venv\Scripts\python.exe -m packages.ml.cli inspect --model data/ml/model.json
```

Stop the API and activate the artifact:

```powershell
$env:ML_MODEL_PATH = "data/ml/model.json"
$env:ML_ALLOW_DEMO_MODEL = "false"
$env:RAG_ENABLE_OLLAMA = "false"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir apps/api --reload
```

The training pipeline uses repository-disjoint splitting, training-only standardization, balanced logistic regression, validation threshold selection and an untouched holdout. It records metrics (precision, recall, macro F1, ROC AUC, average precision, Brier score), baselines, feature-schema version and artifact/dataset hashes. The score is not a calibrated probability of a bug.

See [the complete ML workflow](docs/phase-05-ml-review-priority.md).

## Evidence and retrieval

Vindex stores finding references and bounded AST structure, then retrieves context from the same scan/file/blob plus relevant curated rule guidance. The default explanation returns evidence references and a suggested verification test. It does not require a generative model and does not invent a source patch.

The backend retains an **optional** local Ollama adapter, disabled by default. It is not part of the required workflow or the ML classifier. Retrieval is structural and rule-based, not a full-source embedding/vector database.

## API

All resource endpoints below have the prefix `/api/v1`.

| Method | Route | Purpose |
|---|---|---|
| POST | /repositories | Import repository |
| POST | /repositories/{id}/prs/sync | Sync pull requests |
| POST | /scans | Submit or reuse a scan |
| GET | /scans/{id} | Retrieve status |
| GET | /scans/{id}/findings | Browse findings |
| POST | /findings/{id}/explanation | Retrieve grounded explanation |
| PATCH | /findings/{id}/review | Save a manual decision |
| GET | /findings/{id}/review-history | Read decision history |
| PUT | /scans/{id}/label | Save independent training label |
| GET | /scans/{id}/risk | Score eligible scan |
| GET | /analytics/repositories/{id} | Repository analytics |
| GET | /analytics/compare | Compare same-PR scans |
| GET | /scans/{id}/export | Download JSON report |

## Testing

```powershell
.\.venv\Scripts\python.exe -m pytest apps/api/tests -q

cd apps/web
npm.cmd ci
npm.cmd run build
npx.cmd playwright install chromium
npm.cmd run test:browser
```

For real local services, run from the root after starting the stack:

```powershell
.\.venv\Scripts\python.exe scripts/smoke_live.py
```

The optional end-to-end CLI parameters allow an explicit public repo and PR to be imported and scanned; the checker does not write unless requested. See [release checklist](docs/release-checklist.md).

## Implementation status

| Area | Status / requirement |
|---|---|
| Public Python PR review pipeline | Implemented; real operation requires local database, queue, worker and GitHub access. |
| React workspace, findings, explanations, review history, analytics, export | Implemented; useful without a model. |
| Offline ML training and inference | Implemented; requires a valid artifact. A synthetic experiment is available. |
| Real ML experiment | Requires authorized independent labels, sufficient group diversity and evaluation; no claim of real predictive accuracy. |
| Isolated demo, automated test suite, CI configuration | Implemented; GitHub Actions execution depends on the repository's CI environment. |
| Private GitHub App integration and multi-user RBAC | Future extension. |
| Full-source vector retrieval and automated patch generation | Not implemented. |
| Public production deployment | Future work: identity/authorization, TLS, operational security, monitoring and live-service validation. |

### Verification record

**Previously verified:** 117 backend tests passed, as did the TypeScript/Vite production build and desktop/mobile browser suite. The local workspace screenshots above additionally show a completed public-repository review; they do not constitute independent end-to-end verification of every integration. The browser suite exercises real FastAPI with migrated temporary SQLite, simulated GitHub/queue and a synthetic model, including scan flow, report export, explanations, manual decisions, comparison, access gate, aligned dashboard cards and the expected missing-model UI (simulated API response). A full live-service integration validation should still be performed in the target environment; the optional LLM adapter was tested with mocked responses. One upstream Starlette/httpx deprecation warning remains.

### Privacy and boundaries

- The analyzer does not execute reviewed code, clone repos or persist raw source/diff in retrieval chunks.
- Review artifacts retain metadata and line references; do not add credentials or private content in notes.
- The optional workspace access key is local shared-key gating, not multi-user authentication or tenant isolation.
- Keep development services bound to loopback and do not commit `.env`, local model/dataset files, keys or dependencies.
- Findings and model scores assist a human reviewer; they do not certify security, correctness or defect resolution.

## Further documentation

- [Architecture and trust boundaries](docs/architecture.md)
- [Portfolio demo walkthrough](docs/demo.md)
- [Release checklist](docs/release-checklist.md)
- [ML experiment details](docs/phase-05-ml-review-priority.md)
- [Changelog](CHANGELOG.md)
