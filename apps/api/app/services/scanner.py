"""Snapshot analysis, persistent state transitions and cooperative cancellation."""
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from collections.abc import Callable
import hashlib
import json
import logging
from time import monotonic
from uuid import UUID

from sqlalchemy import select, update, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.models import Finding, PullRequest, Repository, Scan, ScanFile, ScanFeatures, ScanContextChunk
from app.schemas.api import ScanCreate
from app.services.github import GitHubChangedFile, GitHubClient, GitHubPullRequestDetail
from app.services.repositories import require_repository
from packages.analyzer.diff import DiffError, parse_patch, verify_patch
from packages.ml.features import FEATURE_SCHEMA_VERSION, extract_features
from packages.rag.chunks import CONTEXT_SCHEMA, ContextChunk, structural_chunks
from packages.analyzer.python_rules import (
    AnalysisError, Candidate, RULESET_VERSION, analyze_python, decode_source,
)

logger = logging.getLogger(__name__)
ACTIVE_STATES = ("queued", "running", "completed")
MAX_TOTAL_CHANGED_LINES = 5_000
MAX_WALL_SECONDS = 90
MAX_FILES_LISTED = 100


@dataclass(frozen=True)
class Snapshot:
    repo_id: UUID
    pr_id: UUID
    provider_repo_id: int
    provider_pr_id: int
    owner: str
    name: str
    number: int
    base_sha: str
    head_sha: str


@dataclass
class FileResult:
    path: str
    language: str | None
    additions: int
    deletions: int
    state: str
    reason: str | None = None
    blob_sha: str | None = None
    findings: list[Candidate] = field(default_factory=list)
    context_chunks: list[ContextChunk] = field(default_factory=list)


@dataclass
class ReviewResult:
    files: list[FileResult]
    omitted: int
    error_code: str | None


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _config_hash(max_python_files: int) -> str:
    config = {
        "rules": RULESET_VERSION,
        "feature_schema": FEATURE_SCHEMA_VERSION,
        "context_schema": CONTEXT_SCHEMA,
        "max_python_files": max_python_files,
        "max_total_changed_lines": MAX_TOTAL_CHANGED_LINES,
        "max_files_listed": MAX_FILES_LISTED,
    }
    return hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()


def _safe_path(path: str) -> bool:
    # Paths are metadata only. They are never joined to a local filesystem path.
    return (
        not path.startswith("/") and "\\" not in path
        and all(part not in ("", ".", "..") for part in path.split("/"))
        and all(ord(char) >= 32 and ord(char) != 127 for char in path)
        and len(path) <= 1024
    )


def _same_snapshot(details: GitHubPullRequestDetail, snapshot: Snapshot) -> bool:
    return (
        details.id == snapshot.provider_pr_id
        and details.number == snapshot.number
        and details.base.sha.lower() == snapshot.base_sha.lower()
        and details.head.sha.lower() == snapshot.head_sha.lower()
    )


def _scan_file(file: GitHubChangedFile, github: GitHubClient,
               head_owner: str, head_name: str) -> FileResult:
    result = FileResult(
        path=file.filename, language="python", additions=file.additions,
        deletions=file.deletions, state="skipped",
    )
    if file.status not in ("added", "modified", "renamed", "copied", "changed"):
        result.reason = "deleted_or_unsupported_change"
        return result
    if not file.additions:
        result.reason = "no_added_lines"
        return result
    if not file.patch:
        result.reason = "patch_unavailable"
        return result

    try:
        parsed = parse_patch(file.patch)
        raw = github.get_blob(head_owner, head_name, file.sha)
        source = decode_source(raw)
        added = verify_patch(parsed, source, file.additions, file.deletions)
        result.findings = analyze_python(source, added)
        result.context_chunks = structural_chunks(source, added)
    except DiffError as exc:
        result.reason = str(exc)
        return result
    except AnalysisError as exc:
        result.reason = str(exc)
        return result
    except ApiError as exc:
        result.reason = exc.code
        return result

    result.state = "analyzed"
    result.blob_sha = file.sha.lower()
    return result


def review_snapshot(
    github: GitHubClient, snapshot: Snapshot, max_python_files: int,
    on_progress: Callable[[str, int, int | None], None] | None = None,
) -> ReviewResult:
    """Collect findings in memory; persist only after verifying the PR again."""
    def report(stage: str, processed: int = 0, total: int | None = None):
        if on_progress is not None:
            on_progress(stage, processed, total)

    deadline = monotonic() + MAX_WALL_SECONDS
    report("verifying_snapshot")
    base = github.get_repository(snapshot.owner, snapshot.name)
    if base.id != snapshot.provider_repo_id:
        raise ApiError(409, "repository_identity_changed", "Re-import the public repository.")
    owner, name = base.owner.login, base.name
    before = github.get_pull_request(owner, name, snapshot.number)
    if not _same_snapshot(before, snapshot):
        raise ApiError(409, "pr_snapshot_changed", "Sync pull requests before scanning.")
    if before.head.repo is None or before.head.repo.private:
        raise ApiError(403, "head_repo_unavailable", "The public head repository is unavailable.")
    head = before.head.repo
    if head.id == base.id:
        head_owner, head_name = owner, name
    else:
        resolved_head = github.get_repository(head.owner.login, head.name)
        if resolved_head.id != head.id:
            raise ApiError(409, "head_repo_identity_changed", "Head repository identity changed.")
        head_owner, head_name = resolved_head.owner.login, resolved_head.name

    report("collecting_files")
    files, has_more = github.list_changed_files(owner, name, snapshot.number)
    if len(files) > before.changed_files or (has_more and len(files) == before.changed_files):
        raise ApiError(502, "github_file_count_mismatch", "Changed-file count is inconsistent.")
    omitted = before.changed_files - len(files)
    results = []
    attempted = changed_lines = 0
    stop_reason = None
    report("analyzing", 0, before.changed_files)
    for position, file in enumerate(files):
        report("analyzing", position, before.changed_files)
        if not _safe_path(file.filename):
            omitted += 1
            continue
        is_python = file.filename.lower().endswith(".py")
        result = FileResult(
            file.filename, "python" if is_python else None,
            file.additions, file.deletions, "skipped",
        )
        if not is_python:
            result.reason = "unsupported_language"
        elif file.status == "removed":
            result.reason = "deleted_file"
        elif not file.additions:
            result.reason = "no_added_lines"
        elif not file.patch:
            result.reason = "patch_unavailable"
        elif stop_reason:
            result.reason = stop_reason
        elif monotonic() >= deadline:
            stop_reason = result.reason = "scan_time_limit"
        elif attempted >= max_python_files:
            result.reason = "python_file_limit"
        elif changed_lines + file.additions + file.deletions > MAX_TOTAL_CHANGED_LINES:
            result.reason = "changed_line_limit"
        else:
            attempted += 1
            changed_lines += file.additions + file.deletions
            result = _scan_file(file, github, head_owner, head_name)
            if result.reason in {"github_rate_limit", "github_timeout", "github_unavailable"}:
                stop_reason = result.reason
        results.append(result)

    report("verifying_result", len(files), before.changed_files)
    # File listing is not SHA-addressable. Do not retain findings if PR changed.
    after = github.get_pull_request(owner, name, snapshot.number)
    if (not _same_snapshot(after, snapshot)
        or after.changed_files != before.changed_files
        or after.head.repo is None
        or after.head.repo.private
        or after.head.repo.id != head.id):
        raise ApiError(409, "pr_snapshot_changed", "Pull request changed during scan. Sync and retry.")

    error_code = stop_reason
    if omitted or has_more:
        error_code = error_code or "file_list_partial"
    if not any(result.state == "analyzed" for result in results):
        error_code = error_code or "no_python_files_analyzed"
    return ReviewResult(results, omitted, error_code)


def _existing_scan(db: Session, snapshot: Snapshot, config: str) -> Scan | None:
    return db.scalar(
        select(Scan).where(
            Scan.pr_id == snapshot.pr_id,
            Scan.base_sha == snapshot.base_sha,
            Scan.head_sha == snapshot.head_sha,
            Scan.config_hash == config,
            Scan.status.in_(ACTIVE_STATES),
        )
    )


def _persist_result(db: Session, scan_id: UUID, result: ReviewResult) -> Scan:
    scan = db.scalar(select(Scan).where(Scan.id == scan_id).with_for_update()
                     .execution_options(populate_existing=True))
    if scan is None or scan.status != "running":
        db.rollback()
        raise ScanStopped()
    for file in result.files:
        row = ScanFile(
            scan_id=scan.id, path=file.path, language=file.language,
            additions=file.additions, deletions=file.deletions,
            analysis_state=file.state, skip_reason=file.reason,
        )
        db.add(row)
        db.flush()
        if file.state == 'analyzed' and file.blob_sha:
            for chunk in file.context_chunks:
                db.add(ScanContextChunk(
                    scan_id=scan.id, file_id=row.id, blob_sha=file.blob_sha, schema_version=CONTEXT_SCHEMA,
                    kind=chunk.kind, start_line=chunk.start_line, end_line=chunk.end_line, changed_lines=chunk.changed_lines,
                ))
        for candidate in file.findings:
            fingerprint = hashlib.sha256(
                json.dumps(
                    [file.path, candidate.rule_id, candidate.start_line,
                     candidate.end_line, file.blob_sha],
                    ensure_ascii=False,
                ).encode()
            ).hexdigest()
            db.add(Finding(
                scan_id=scan.id, file_id=row.id,
                rule_id=candidate.rule_id, severity=candidate.severity,
                category=candidate.category, start_line=candidate.start_line,
                end_line=candidate.end_line, message=candidate.message,
                evidence_ref=f"blob:{file.blob_sha}", fingerprint=fingerprint,
                review_status="open",
            ))
    scan.skipped_count = result.omitted + sum(file.state != "analyzed" for file in result.files)
    scan.error_code = result.error_code
    scan.status = "partial" if scan.skipped_count or result.error_code else "completed"
    scan.progress = 100
    scan.stage = scan.status
    scan.finished_at = _utc_now()
    scan.heartbeat_at = scan.finished_at
    features = extract_features(result.files, result.omitted)
    db.add(ScanFeatures(
        scan_id=scan.id, schema_version=FEATURE_SCHEMA_VERSION, features=features,
        eligible_for_training=scan.status == "completed" and features["python_files_analyzed"] > 0,
    ))
    db.commit()
    db.refresh(scan)
    return scan


class ScanStopped(Exception):
    """The persisted scan is no longer running (canceled, recovered, or removed)."""


def _reload(db: Session, scan_id: UUID) -> Scan | None:
    return db.scalar(select(Scan).where(Scan.id == scan_id)
                     .execution_options(populate_existing=True))


def mark_failed(db: Session, scan_id: UUID, code: str, *, queued_only: bool = False) -> Scan | None:
    db.rollback()
    states = ("queued",) if queued_only else ("queued", "running")
    now = _utc_now()
    db.execute(update(Scan).where(Scan.id == scan_id, Scan.status.in_(states)).values(
        status="failed", stage="failed", error_code=code,
        finished_at=now, heartbeat_at=now,
    ))
    db.commit()
    return _reload(db, scan_id)


def create_scan(db: Session, payload: ScanCreate) -> tuple[Scan, bool]:
    repository = require_repository(db, payload.repo_id)
    pr = db.scalar(select(PullRequest).where(
        PullRequest.id == payload.pr_id, PullRequest.repo_id == payload.repo_id,
    ).with_for_update())
    if pr is None:
        raise ApiError(404, "pull_request_not_found", "Pull request not found in this repository.")
    snapshot = Snapshot(
        repo_id=repository.id, pr_id=pr.id, provider_repo_id=repository.provider_repo_id,
        provider_pr_id=pr.provider_pr_id, owner=repository.owner, name=repository.name,
        number=pr.number, base_sha=pr.base_sha, head_sha=pr.head_sha,
    )
    config = _config_hash(payload.max_python_files)
    existing = _existing_scan(db, snapshot, config)
    if existing is not None:
        db.commit()
        db.refresh(existing)
        return existing, False

    scan = Scan(
        repo_id=snapshot.repo_id, pr_id=snapshot.pr_id,
        base_sha=snapshot.base_sha, head_sha=snapshot.head_sha,
        config_hash=config, status="queued", stage="queued", progress=0,
        max_python_files=payload.max_python_files, heartbeat_at=_utc_now(),
    )
    db.add(scan)
    try:
        db.flush()
        scan_id = scan.id
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = _existing_scan(db, snapshot, config)
        if existing is not None:
            db.commit()
            db.refresh(existing)
            return existing, False
        raise ApiError(409, "scan_conflict", "Unable to create scan. Retry.") from None
    return _reload(db, scan_id), True


def _report_progress(db: Session, scan_id: UUID, stage: str,
                     processed: int, total: int | None) -> None:
    if stage == "verifying_snapshot":
        progress = 5
    elif stage == "collecting_files":
        progress = 15
    elif stage == "analyzing":
        progress = 20 + int(65 * processed / total) if total else 20
    elif stage == "verifying_result":
        progress = 90
    elif stage == "persisting":
        progress = 95
    else:
        raise ValueError("Unknown progress stage")
    result = db.execute(update(Scan).where(
        Scan.id == scan_id, Scan.status == "running"
    ).values(
        stage=stage, progress=progress, processed_files=processed,
        total_files=total, heartbeat_at=_utc_now(),
    ))
    db.commit()
    if result.rowcount != 1:
        raise ScanStopped()


def execute_scan(db: Session, github: GitHubClient, scan_id: UUID) -> Scan | None:
    # Claim queued work exactly once. Duplicate job deliveries become no-ops.
    now = _utc_now()
    claim = db.execute(update(Scan).where(Scan.id == scan_id, Scan.status == "queued").values(
        status="running", stage="verifying_snapshot", started_at=now, heartbeat_at=now, progress=5,
    ))
    db.commit()
    if claim.rowcount != 1:
        return _reload(db, scan_id)

    try:
        scan = _reload(db, scan_id)
        pr = db.get(PullRequest, scan.pr_id)
        repository = db.get(Repository, scan.repo_id)
        if pr is None or repository is None:
            raise ApiError(404, "snapshot_unavailable", "Stored snapshot is unavailable.")
        snapshot = Snapshot(
            repo_id=scan.repo_id, pr_id=scan.pr_id,
            provider_repo_id=repository.provider_repo_id, provider_pr_id=pr.provider_pr_id,
            owner=repository.owner, name=repository.name, number=pr.number,
            base_sha=scan.base_sha, head_sha=scan.head_sha,
        )
        max_python_files = scan.max_python_files
        if max_python_files is None or not 1 <= max_python_files <= 20:
            raise ApiError(409, "scan_config_unavailable", "Legacy scan configuration is unavailable.")
        db.commit()

        def report(stage: str, processed: int, total: int | None):
            _report_progress(db, scan_id, stage, processed, total)

        result = review_snapshot(github, snapshot, max_python_files, on_progress=report)
        # Use persisted progress so unknown/omitted paths are not claimed as analyzed.
        row = _reload(db, scan_id)
        processed, total = row.processed_files or 0, row.total_files
        db.commit()
        report("persisting", processed, total)
        return _persist_result(db, scan_id, result)
    except ScanStopped:
        db.rollback()
        return _reload(db, scan_id)
    except ApiError as exc:
        return mark_failed(db, scan_id, exc.code)
    except Exception as exc:
        logger.error("Scan %s failed unexpectedly (%s)", scan_id, type(exc).__name__)
        return mark_failed(db, scan_id, "internal_scan_error")


def cancel_scan(db: Session, scan_id: UUID) -> Scan:
    now = _utc_now()
    db.execute(update(Scan).where(
        Scan.id == scan_id, Scan.status.in_(("queued", "running"))
    ).values(
        status="canceled", stage="canceled", error_code="user_canceled",
        finished_at=now, heartbeat_at=now,
    ))
    db.commit()
    scan = _reload(db, scan_id)
    if scan is None:
        raise ApiError(404, "scan_not_found", "Scan not found.")
    if scan.status != "canceled":
        raise ApiError(409, "scan_terminal", "Only a queued or running scan can be canceled.")
    return scan


def recover_stale(db: Session, queue, stale_after_seconds: int) -> tuple[list[UUID], list[UUID]]:
    # Do not alter active Redis jobs. Mark only stale orphan/terminal jobs as failed.
    cutoff = _utc_now() - timedelta(seconds=stale_after_seconds)
    heartbeat = func.coalesce(Scan.heartbeat_at, Scan.started_at, Scan.created_at)
    condition = (Scan.status.in_(("queued", "running")), heartbeat < cutoff)
    candidates = list(db.scalars(select(Scan.id).where(*condition).order_by(heartbeat).limit(50)))
    db.commit()
    recovered = []
    for scan_id in candidates:
        queue_status = queue.job_status(scan_id)
        if queue_status not in {"missing", "failed", "finished", "stopped", "canceled"}:
            continue
        now = _utc_now()
        result = db.execute(update(Scan).where(Scan.id == scan_id, *condition).values(
            status="failed", stage="failed", error_code="orphaned_scan",
            finished_at=now, heartbeat_at=now,
        ))
        db.commit()
        if result.rowcount == 1:
            recovered.append(scan_id)
    return candidates, recovered
