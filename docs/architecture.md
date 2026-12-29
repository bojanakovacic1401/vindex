# Architecture and trust boundaries

## Flow

1. The API accepts an exact public GitHub repository URL and imports stable
   provider identities. PR sync retrieves a bounded page of recent snapshots.
2. Scan submission pins base/head SHAs and an analysis configuration digest.
   Identical eligible snapshots can be reused. The API commits the scan
   before enqueuing the JSON-serialized UUID in Redis.
3. The RQ worker claims the persisted scan, checks the current PR detail
   against the requested snapshot, fetches public changed-file metadata
   and verifies Git blob hashes. It never clones or executes repository code.
4. The analyzer maps added diff lines, parses bounded Python source, applies
   static rules and records file-level outcomes. Incomplete coverage is
   explicitly classified as partial. Structure metadata records bounded
   AST spans, without source text or identifier/literal values.
5. PostgreSQL persists findings, features, scan state, review labels,
   retrieved context and review event history. Alembic revisions 0001–0005
   govern schema upgrades.
6. Offline model training uses an independently labelled dataset or an
   explicitly synthetic demonstration dataset. Inference is pure Python
   over a validated model artifact and compatible features. Ineligible or
   unmodelled scans return unavailable rather than invented scores.
7. The explanation service scopes evidence to the exact scan/file/blob
   and retrieves original rule guidance. Optional Ollama receives only
   fact metadata and curated guidance over its fixed loopback endpoint.
   Structured output and citations are checked, but factual correctness
   still requires a reviewer.
8. React presents real API state, scan/report export, manual decisions and
   repository analytics. The optional shared key is memory-only in the
   browser and is validated at the API boundary.

## Module boundaries

| Path | Responsibility |
|---|---|
| apps/api/app/routers | HTTP endpoints and validation |
| apps/api/app/services | Repository, scan, inference, retrieval, review workflows |
| apps/api/app/models | ORM data entities |
| apps/api/app/workers | Queue entrypoints |
| apps/api/migrations | Schema history |
| packages/analyzer | Diff mapping and AST heuristics |
| packages/ml | Feature schema, dataset, training, artifact, inference |
| packages/rag | Structural chunks, curated retrieval, optional local generation |
| apps/web | Browser interface |
| infra | Local database/queue/API/web container definitions |
| scripts | Isolated demo launcher and explicit integration check |

## Data and limitations

- A GitHub public repository is not a grant of unrestricted reuse. Review
  authorized material and comply with its license. No raw source is retained
  in structural chunks; metadata, paths, findings and manual review notes
  remain in the database, so avoid storing private data or secrets in notes.
- Public GitHub requests are unauthenticated and rate-limited. API behavior
  is resilient to bounded requests and failures but live availability is
  outside the system's control.
- Static analyzer output is an advisory heuristic. Reports preserve
  skipped-file reasons and snapshot references.
- RAG is structural retrieval plus curated guidance, not full-source vector
  embedding search. The optional model's citations are checked, not a proof
  of semantic correctness.
- Review status changes are manual annotations, not proof of remediation.
  Group count deltas do not establish defect identity or resolution.
- The local shared key is not a multi-user identity, role or tenant model.
  Do not expose this MVP directly to the internet; production requires
  authentication/authorization, transport security, operational hardening
  and monitoring.
