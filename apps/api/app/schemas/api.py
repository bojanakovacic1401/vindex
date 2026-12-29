from datetime import datetime
from typing import Generic, TypeVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int


class RepositoryCreate(BaseModel):
    url: str = Field(min_length=1, max_length=250)


class OrmResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class RepositoryResponse(OrmResponse):
    id: UUID
    provider_repo_id: int
    owner: str
    name: str
    full_name: str
    default_branch: str
    html_url: str
    description: str | None
    connected_at: datetime
    last_synced_at: datetime | None


class PullRequestResponse(OrmResponse):
    id: UUID
    repo_id: UUID
    provider_pr_id: int
    number: int
    title: str
    state: str
    author_login: str | None
    draft: bool
    base_ref: str
    head_ref: str
    base_sha: str
    head_sha: str
    created_at: datetime
    updated_at: datetime


class SyncResponse(BaseModel):
    processed: int
    created: int
    updated: int
    has_more: bool
    synced_at: datetime


class ScanCreate(BaseModel):
    repo_id: UUID
    pr_id: UUID
    max_python_files: int = Field(default=10, ge=1, le=20)


class ScanResponse(OrmResponse):
    id: UUID
    repo_id: UUID
    pr_id: UUID
    base_sha: str
    head_sha: str
    config_hash: str
    status: str
    progress: int
    stage: str
    max_python_files: int | None
    processed_files: int | None
    total_files: int | None
    heartbeat_at: datetime | None
    skipped_count: int
    error_code: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class ScanFileResponse(OrmResponse):
    id: UUID
    scan_id: UUID
    path: str
    language: str | None
    additions: int
    deletions: int
    analysis_state: str
    skip_reason: str | None


class FindingResponse(OrmResponse):
    id: UUID
    scan_id: UUID
    file_id: UUID
    rule_id: str
    severity: str
    category: str
    start_line: int
    end_line: int
    message: str
    evidence_ref: str | None
    fingerprint: str
    review_status: str

class ScanFeaturesResponse(OrmResponse):
    scan_id: UUID
    schema_version: str
    features: dict[str, int | float]
    eligible_for_training: bool
    computed_at: datetime


class RecoveryResponse(BaseModel):
    checked: int
    recovered: int
    scan_ids: list[UUID]


class ScanContextResponse(BaseModel):
    repository: RepositoryResponse
    pull_request: PullRequestResponse
