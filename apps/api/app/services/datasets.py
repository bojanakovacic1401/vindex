"""Manual labels and explicitly scoped, pseudonymous dataset export."""
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.models import ReviewLabel, Scan, ScanFeatures, Repository
from packages.ml.dataset import Dataset, DatasetRow, utc_now
from packages.ml.schema import FEATURE_SCHEMA_VERSION, LABEL_SCHEMA, vectorize
from packages.ml.storage import digest


def require_eligible(db: Session, scan_id: UUID, *, lock: bool = False) -> tuple[Scan, ScanFeatures]:
    scan = db.get(Scan, scan_id)
    if scan is None:
        raise ApiError(404, "scan_not_found", "Scan not found.")
    query = select(ScanFeatures).where(ScanFeatures.scan_id == scan_id)
    if lock:
        query = query.with_for_update()
    features = db.scalar(query)
    if (
        features is None or scan.status != "completed" or not features.eligible_for_training
        or features.schema_version != FEATURE_SCHEMA_VERSION
    ):
        raise ApiError(409, "scan_not_eligible", "A completed scan with compatible analyzed Python features is required.")
    try:
        vectorize(features.features)
        if features.features["python_files_analyzed"] <= 0:
            raise ValueError("No analyzed Python files")
    except ValueError:
        raise ApiError(409, "invalid_features", "Stored features are incompatible with the current schema.") from None
    return scan, features


def set_label(db: Session, scan_id: UUID, label: str) -> ReviewLabel:
    require_eligible(db, scan_id, lock=True)
    row = db.get(ReviewLabel, scan_id)
    if row is None:
        row = ReviewLabel(scan_id=scan_id)
        db.add(row)
    row.label = label
    row.rubric_version = LABEL_SCHEMA
    row.labeled_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(row)
    return row


def remove_label(db: Session, scan_id: UUID) -> None:
    require_eligible(db, scan_id, lock=True)
    row = db.get(ReviewLabel, scan_id)
    if row is not None:
        db.delete(row)
        db.commit()


def _stamp(value: datetime) -> str:
    # SQLite omits timezone metadata on retrieval; all application timestamps are UTC.
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


def build_dataset(db: Session, repo_ids: list[UUID], license_note: str) -> Dataset:
    """No implicit export of all repositories. Retain only independently labeled snapshots."""
    if not repo_ids or len(set(repo_ids)) > 100:
        raise ValueError("Explicitly select 1–100 authorized repository IDs")
    repo_ids = list(set(repo_ids))
    known = set(db.scalars(select(Repository.id).where(Repository.id.in_(repo_ids))).all())
    if known != set(repo_ids):
        raise ValueError("One or more selected repositories do not exist")
    rows = db.execute(
        select(Scan, ScanFeatures, ReviewLabel)
        .join(ScanFeatures, ScanFeatures.scan_id == Scan.id)
        .join(ReviewLabel, ReviewLabel.scan_id == Scan.id)
        .where(
            Scan.repo_id.in_(repo_ids), Scan.status == "completed",
            ScanFeatures.eligible_for_training.is_(True),
            ScanFeatures.schema_version == FEATURE_SCHEMA_VERSION,
            ReviewLabel.rubric_version == LABEL_SCHEMA,
            ReviewLabel.label.in_(("routine_review", "review_advised")),
        )
        .order_by(ReviewLabel.labeled_at.desc(), Scan.id)
        .limit(20001)
    ).all()
    if len(rows) > 20000:
        raise ValueError("Dataset export exceeds 20,000 labeled scans")
    selected: dict[str, DatasetRow] = {}
    for scan, feature, manual in rows:
        # Same PR snapshot under different scan configurations must not appear twice.
        snapshot = digest([str(scan.repo_id), str(scan.pr_id), scan.base_sha, scan.head_sha])
        existing = selected.get(snapshot)
        if existing is not None:
            if existing.label != manual.label:
                raise ValueError("Conflicting labels on the same PR snapshot; reconcile them before export.")
            continue
        selected[snapshot] = DatasetRow(
            snapshot_id=snapshot, repo_group=digest(["repo", str(scan.repo_id)]),
            captured_at=_stamp(feature.computed_at), labeled_at=_stamp(manual.labeled_at),
            label=manual.label, features=feature.features,
        )
    if not selected:
        raise ValueError("No eligible manual labels in the selected repositories.")
    return Dataset(
        source="manual_review", created_at=utc_now(), license_note=license_note.strip(),
        rows=[selected[key] for key in sorted(selected)],
    )


def dataset_summary(db: Session) -> dict:
    conditions = (
        Scan.status == "completed", ScanFeatures.eligible_for_training.is_(True),
        ScanFeatures.schema_version == FEATURE_SCHEMA_VERSION,
    )
    candidates = db.scalar(select(func.count()).select_from(Scan)
                           .join(ScanFeatures, ScanFeatures.scan_id == Scan.id).where(*conditions)) or 0
    labels = dict(db.execute(
        select(ReviewLabel.label, func.count()).select_from(ReviewLabel)
        .join(Scan, Scan.id == ReviewLabel.scan_id)
        .join(ScanFeatures, ScanFeatures.scan_id == Scan.id)
        .where(*conditions, ReviewLabel.rubric_version == LABEL_SCHEMA)
        .group_by(ReviewLabel.label)
    ).all())
    labeled = sum(labels.values())
    return {
        "eligible_scans": candidates,
        "labels": {name: labels.get(name, 0) for name in ("routine_review", "review_advised", "uncertain")},
        "unlabeled_scans": candidates - labeled,
        "note": "Counts are per scan, before snapshot deduplication and explicit dataset selection.",
        "label_schema": LABEL_SCHEMA, "feature_schema": FEATURE_SCHEMA_VERSION,
    }
