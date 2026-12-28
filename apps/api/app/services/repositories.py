from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.models import PullRequest, Repository
from app.schemas.api import SyncResponse
from app.services.github import GitHubClient, GitHubRepository, parse_github_url


def require_repository(db: Session, repo_id: UUID) -> Repository:
    repository = db.get(Repository, repo_id)
    if repository is None:
        raise ApiError(404, "repository_not_found", "Repository not found.")
    return repository


def _update_repository(repository: Repository, info: GitHubRepository) -> None:
    repository.owner = info.owner.login
    repository.name = info.name
    repository.full_name = f"{info.owner.login}/{info.name}"
    repository.default_branch = info.default_branch
    repository.html_url = f"https://github.com/{repository.full_name}"
    repository.description = info.description


def import_repository(db: Session, github: GitHubClient, url: str) -> tuple[Repository, bool]:
    owner, name = parse_github_url(url)
    info = github.get_repository(owner, name)
    repository = db.scalar(
        select(Repository).where(Repository.provider_repo_id == info.id)
    )
    created = repository is None
    if repository is None:
        repository = Repository(provider_repo_id=info.id)
        db.add(repository)
    _update_repository(repository, info)
    try:
        db.commit()
    except IntegrityError:
        # Handle a competing import: reuse the row keyed by GitHub's stable ID.
        db.rollback()
        repository = db.scalar(
            select(Repository).where(Repository.provider_repo_id == info.id)
        )
        if repository is None:
            raise ApiError(409, "repository_conflict", "Unable to save repository. Retry.") from None
        _update_repository(repository, info)
        db.commit()
        created = False
    db.refresh(repository)
    return repository, created


def sync_pull_requests(
    db: Session, github: GitHubClient, repo_id: UUID, limit: int
) -> SyncResponse:
    repository = require_repository(db, repo_id)
    # Re-check visibility and stable identity before pulling data from a stored path.
    info = github.get_repository(repository.owner, repository.name)
    if info.id != repository.provider_repo_id:
        raise ApiError(409, "repository_identity_changed", "Repository identity changed. Re-import it.")
    records, has_more = github.list_pull_requests(info.owner.login, info.name, limit)
    # Serialize DB updates for this repository (PostgreSQL row lock),
    # after the external requests complete, then refresh current values.
    repository = db.scalar(
        select(Repository).where(Repository.id == repo_id).with_for_update()
        .execution_options(populate_existing=True)
    )
    if repository is None:
        raise ApiError(404, "repository_not_found", "Repository not found.")
    _update_repository(repository, info)

    existing = {
        pr.number: pr
        for pr in db.scalars(
            select(PullRequest).where(
                PullRequest.repo_id == repo_id,
                PullRequest.number.in_([pr.number for pr in records]),
            )
        )
    } if records else {}
    created = updated = 0
    for record in records:
        row = existing.get(record.number)
        if row is None:
            row = PullRequest(repo_id=repo_id, number=record.number)
            db.add(row)
            created += 1
        else:
            # A slow response must not overwrite a newer snapshot.
            row_updated_at = row.updated_at
            if row_updated_at.tzinfo is None:
                row_updated_at = row_updated_at.replace(tzinfo=timezone.utc)
            if record.updated_at < row_updated_at:
                continue
            updated += 1

        row.provider_pr_id = record.id
        row.title = record.title
        row.state = record.state
        row.author_login = record.user.login if record.user else None
        row.draft = record.draft
        row.base_ref, row.base_sha = record.base.ref, record.base.sha
        row.head_ref, row.head_sha = record.head.ref, record.head.sha
        row.created_at, row.updated_at = record.created_at, record.updated_at

    synced_at = datetime.now(timezone.utc)
    repository.last_synced_at = synced_at
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ApiError(409, "sync_conflict", "Concurrent sync conflict. Retry the request.") from None

    return SyncResponse(
        processed=len(records), created=created, updated=updated,
        has_more=has_more, synced_at=synced_at,
    )
