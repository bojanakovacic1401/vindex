# Changelog

## 0.1.0 — Local portfolio MVP

### Dashboard and portfolio polish
- Align overview cards in a common two-column grid on wide screens.
- Remove the redundant local service card; keep API status and health endpoints.
- Distinguish missing/disabled/invalid ML models from scan failures.
- Add actionable offline model setup and separate optional training-label guidance.
- Extend browser checks for aligned cards and expected missing-model states.
- Refresh the README, architecture overview, setup steps and demo screenshots.

### Final release
- Isolated demo launcher with explicit demo provenance and a per-session key.
- Demonstration fixture now uses actual Alembic migrations.
- Added local-service integration check with opt-in public PR workflow.
- Added same-PR scan comparison browser coverage, HTTP adapter tests, and
  safer test configuration isolation.
- CI runs ML-aware pytest, TypeScript build and Playwright browser test.
- Added setup templates, architecture, screenshots, walkthrough,
  limitations and release checklist.
- Minor keyboard accessibility and reduced-motion improvements.

### Previous implementation stages
- Database schema and public GitHub repository/PR synchronization.
- Verified Python AST/diff analysis with snapshot deduplication.
- RQ/Redis worker and recovery; versioned ML features.
- Offline ML lab, review labels, reports and dashboard metrics.
- React/TypeScript repository and analysis workspace.
- Structural retrieval, optional Ollama, manual review history, repository
  analytics, scan comparison and local workspace access gate.
