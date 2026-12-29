# Portfolio demo — 4–6 minutes

Run the isolated demo with `scripts/run_demo.py` as described in the README.
The UI displays a provenance banner for the synthetic repositories and
model. The default temporary database includes five actual fixture scans, a
same-PR comparison pair and an offline model trained on synthetic data.
Nothing shown represents an assessment of a real company's code.
The generated key applies only to that isolated session.

| Time | Action | Explain |
|---|---|---|
| 0:00 | Open Overview | The dashboard reads API data, with scan lifecycle, historical findings and service state. |
| 0:45 | Repositories → Connect | Use `https://github.com/vindex-fixtures/browser-test` **only in demo mode**. GitHub transport is simulated. |
| 1:15 | Sync PRs, run scan on PR #24 | The job progresses through actual domain services with an in-process fixture queue. |
| 2:00 | Scan detail → Findings | The analyzer examines added Python lines and stores evidence anchors. Explain a finding; point out verification-test advice. |
| 2:45 | Change review status / note | Show durable review history in the temporary database and explain human accountability. |
| 3:20 | Analytics → atlas-api | Compare two scans of the same PR with different configuration; do not label absence as a proven fix. |
| 4:00 | ML Lab | Show grouped holdout evaluation, baseline, feature schema and synthetic model limitations. |
| 4:45 | Reports | Download actual generated JSON, show snapshot ID, file coverage, findings and advisory score. |

## Interview summary

Vindex is a Python-first repository intelligence application. I combined a
FastAPI API, SQLAlchemy/Alembic persistence, RQ/Redis job orchestration,
AST-based change analysis, offline ML training and inference, structural
retrieval with cited review guidance, and a React/TypeScript dashboard.
The system emphasizes snapshot verification, bounded analysis, explicit
coverage and human review rather than automatically modifying repository
code. The demonstration uses simulated provider inputs, and production
security and real-world model validation remain further work.

When discussing technical experience, explain and demonstrate the pieces
you understand; be transparent about assisted development, and distinguish
demonstrated fixture behavior from real service tests.

![Repository analytics with same-PR comparison using demo data](screenshots/analytics.png)
