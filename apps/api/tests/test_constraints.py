from datetime import datetime, timezone

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Finding, PullRequest, Repository, Scan, ScanFile


def add_repo(db, provider_id):
    repo = Repository(
        provider_repo_id=provider_id, owner="example", name=f"repo-{provider_id}",
        full_name=f"example/repo-{provider_id}", default_branch="main",
        html_url=f"https://github.com/example/repo-{provider_id}",
    )
    db.add(repo)
    db.flush()
    return repo


def add_pr(db, repo):
    now = datetime.now(timezone.utc)
    pr = PullRequest(
        repo_id=repo.id, provider_pr_id=100, number=1, title="Test fixture",
        state="open", draft=False, base_ref="main", head_ref="feature",
        base_sha="a"*40, head_sha="b"*40, created_at=now, updated_at=now,
    )
    db.add(pr)
    db.flush()
    return pr


def add_scan(db, repo, pr, **kwargs):
    scan = Scan(
        repo_id=repo.id, pr_id=pr.id, base_sha=pr.base_sha,
        head_sha=pr.head_sha, config_hash="c"*64, **kwargs,
    )
    db.add(scan)
    db.flush()
    return scan


def test_cross_repository_scan_rejected(db_engine):
    with Session(db_engine) as db:
        first = add_repo(db, 1)
        second = add_repo(db, 2)
        pr = add_pr(db, first)
        with pytest.raises(IntegrityError):
            add_scan(db, second, pr)
        db.rollback()


def test_invalid_progress_rejected(db_engine):
    with Session(db_engine) as db:
        repo = add_repo(db, 1)
        pr = add_pr(db, repo)
        with pytest.raises(IntegrityError):
            add_scan(db, repo, pr, progress=101)
        db.rollback()


def test_cross_scan_finding_rejected(db_engine):
    with Session(db_engine) as db:
        repo = add_repo(db, 1)
        pr = add_pr(db, repo)
        first = add_scan(db, repo, pr)
        second = add_scan(db, repo, pr, status="failed")
        file = ScanFile(scan_id=first.id, path="example.py")
        db.add(file)
        db.flush()
        db.add(Finding(
            scan_id=second.id, file_id=file.id, rule_id="TEST",
            severity="medium", category="fixture", start_line=1, end_line=1,
            message="Synthetic test", fingerprint="f"*64,
        ))
        with pytest.raises(IntegrityError):
            db.flush()
        db.rollback()


def test_duplicate_active_snapshot_rejected(db_engine):
    with Session(db_engine) as db:
        repo = add_repo(db, 1)
        pr = add_pr(db, repo)
        first = add_scan(db, repo, pr)
        with pytest.raises(IntegrityError):
            add_scan(db, repo, pr, status="running")
        db.rollback()


def test_retry_after_partial_allowed(db_engine):
    with Session(db_engine) as db:
        repo = add_repo(db, 1)
        pr = add_pr(db, repo)
        partial = add_scan(db, repo, pr, status="partial")
        retry = add_scan(db, repo, pr, status="running")
        assert partial.id != retry.id
        db.commit()
