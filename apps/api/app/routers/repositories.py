from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import ApiError
from app.models import PullRequest, Repository
from app.schemas.api import (
    Page, PullRequestResponse, RepositoryCreate, RepositoryResponse, SyncResponse,
)
from app.services.github import GitHubClient, get_github_client
from app.services.repositories import import_repository, require_repository, sync_pull_requests

router = APIRouter(prefix="/repositories", tags=["Repositories"])
Db = Annotated[Session, Depends(get_db)]
GitHub = Annotated[GitHubClient, Depends(get_github_client)]


@router.post(
    "", response_model=RepositoryResponse, status_code=201,
    responses={200: {"model": RepositoryResponse, "description": "Repository already exists"}},
)
def add_repository(payload: RepositoryCreate, response: Response, db: Db, github: GitHub):
    repository, created = import_repository(db, github, payload.url)
    if not created:
        response.status_code = 200
    return repository


@router.get("", response_model=Page[RepositoryResponse])
def list_repositories(
    db: Db,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    total = db.scalar(select(func.count()).select_from(Repository)) or 0
    rows = db.scalars(
        select(Repository).order_by(Repository.connected_at.desc(), Repository.id)
        .offset(offset).limit(limit)
    ).all()
    return {"items": rows, "total": total, "limit": limit, "offset": offset}


@router.get("/{repo_id}", response_model=RepositoryResponse)
def repository_detail(repo_id: UUID, db: Db):
    return require_repository(db, repo_id)


@router.post("/{repo_id}/prs/sync", response_model=SyncResponse)
def refresh_pull_requests(
    repo_id: UUID, db: Db, github: GitHub,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
):
    return sync_pull_requests(db, github, repo_id, limit)


@router.get("/{repo_id}/prs", response_model=Page[PullRequestResponse])
def list_pull_requests(
    repo_id: UUID, db: Db,
    state: Literal["all", "open", "closed"] = "all",
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    require_repository(db, repo_id)
    conditions = [PullRequest.repo_id == repo_id]
    if state != "all":
        conditions.append(PullRequest.state == state)

    total = db.scalar(select(func.count()).select_from(PullRequest).where(*conditions)) or 0
    rows = db.scalars(
        select(PullRequest).where(*conditions)
        .order_by(PullRequest.updated_at.desc(), PullRequest.id)
        .offset(offset).limit(limit)
    ).all()
    return {"items": rows, "total": total, "limit": limit, "offset": offset}


@router.get("/{repo_id}/prs/{number}", response_model=PullRequestResponse)
def pull_request_detail(repo_id: UUID, number: int, db: Db):
    require_repository(db, repo_id)
    pr = db.scalar(select(PullRequest).where(
        PullRequest.repo_id == repo_id, PullRequest.number == number
    ))
    if pr is None:
        raise ApiError(404, "pull_request_not_found", "Pull request not found.")
    return pr
