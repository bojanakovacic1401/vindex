"""Read-only access to public GitHub metadata. No clone or code execution."""
import re
import base64
import binascii
import hashlib
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Literal

import httpx
from pydantic import BaseModel, Field, StrictBool, ValidationError

from app.core.errors import ApiError
from packages.analyzer.python_rules import MAX_SOURCE_BYTES


OWNER_PATTERN = r"[A-Za-z0-9][A-Za-z0-9-]{0,38}"
REPO_PATTERN = r"[A-Za-z0-9_.-]{1,100}"
REPO_URL = re.compile(rf"https://github\.com/({OWNER_PATTERN})/({REPO_PATTERN})/?")
SHA_PATTERN = r"^(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{64})$"
MAX_RESPONSE_BYTES = 8 * 1024 * 1024


def validate_repo_parts(owner: str, name: str) -> tuple[str, str]:
    if (
        re.fullmatch(OWNER_PATTERN, owner) is None
        or re.fullmatch(REPO_PATTERN, name) is None
        or name in (".", "..")
    ):
        raise ApiError(422, "invalid_repo", "Expected a valid GitHub owner/repository.")
    return owner, name


def parse_github_url(url: str) -> tuple[str, str]:
    match = REPO_URL.fullmatch(url.strip())
    if not match:
        raise ApiError(422, "invalid_repo_url", "Use https://github.com/owner/repository.")
    owner, name = match.groups()
    if name.endswith(".git"):
        name = name[:-4]
    return validate_repo_parts(owner, name)


class GitHubUser(BaseModel):
    login: str = Field(min_length=1, max_length=100)


class GitHubRepository(BaseModel):
    id: int = Field(gt=0)
    owner: GitHubUser
    name: str = Field(min_length=1, max_length=100)
    private: StrictBool
    default_branch: str = Field(min_length=1, max_length=255)
    description: str | None = None


class GitHubRef(BaseModel):
    ref: str = Field(min_length=1, max_length=255)
    sha: str = Field(pattern=SHA_PATTERN)


class GitHubPullRequest(BaseModel):
    id: int = Field(gt=0)
    number: int = Field(gt=0)
    title: str
    state: Literal["open", "closed"]
    user: GitHubUser | None = None
    draft: bool = False
    base: GitHubRef
    head: GitHubRef
    created_at: datetime
    updated_at: datetime


class GitHubHeadRepository(BaseModel):
    id: int = Field(gt=0)
    owner: GitHubUser
    name: str = Field(min_length=1, max_length=100)
    private: StrictBool


class GitHubHeadRef(GitHubRef):
    repo: GitHubHeadRepository | None


class GitHubPullRequestDetail(GitHubPullRequest):
    head: GitHubHeadRef
    changed_files: int = Field(ge=0)


class GitHubChangedFile(BaseModel):
    filename: str = Field(min_length=1, max_length=1024)
    status: str
    sha: str = Field(pattern=SHA_PATTERN)
    additions: int = Field(ge=0)
    deletions: int = Field(ge=0)
    patch: str | None = None


class GitHubBlob(BaseModel):
    sha: str = Field(pattern=SHA_PATTERN)
    size: int = Field(ge=0)
    encoding: Literal["base64"]
    content: str


class GitHubClient:
    def __init__(self, http: httpx.Client):
        self.http = http

    def _get(self, path: str, params: dict | None = None) -> httpx.Response:
        try:
            # Stream the response so even a very large provider blob is bounded.
            with self.http.stream("GET", path, params=params) as remote:
                result = bytearray()
                if remote.status_code == 200:
                    for chunk in remote.iter_bytes(chunk_size=64 * 1024):
                        result.extend(chunk)
                        if len(result) > MAX_RESPONSE_BYTES:
                            raise ApiError(502, "github_response_limit", "GitHub response exceeded the local size limit.")
                headers = httpx.Headers(remote.headers)
                # iter_bytes() returns decoded bytes; do not decode them again.
                for header in ("content-encoding", "content-length", "transfer-encoding"):
                    headers.pop(header, None)
                response = httpx.Response(
                    remote.status_code, headers=headers, content=bytes(result),
                    request=remote.request,
                )
        except httpx.TimeoutException:
            raise ApiError(504, "github_timeout", "GitHub did not respond in time.") from None
        except httpx.HTTPError:
            raise ApiError(502, "github_unavailable", "GitHub could not be reached.") from None

        if response.status_code == 404:
            raise ApiError(404, "github_not_found", "Public GitHub resource not found.")
        if response.status_code == 429 or (
            response.status_code == 403
            and (response.headers.get("x-ratelimit-remaining") == "0"
                 or response.headers.get("retry-after"))
        ):
            raise ApiError(429, "github_rate_limit", "GitHub rate limit reached. Try later.")
        if response.status_code in (401, 403):
            raise ApiError(403, "github_access_denied", "GitHub resource is not accessible publicly.")
        if response.status_code != 200:
            raise ApiError(502, "github_bad_response", "GitHub returned an unexpected response.")
        return response

    def get_repository(self, owner: str, name: str) -> GitHubRepository:
        owner, name = validate_repo_parts(owner, name)
        response = self._get(f"/repos/{owner}/{name}")
        try:
            result = GitHubRepository.model_validate(response.json())
        except (ValueError, ValidationError):
            raise ApiError(502, "github_invalid_data", "Invalid repository metadata.") from None
        if result.private:
            raise ApiError(403, "private_repo", "This local MVP only accepts public repositories.")
        try:
            validate_repo_parts(result.owner.login, result.name)
        except ApiError:
            raise ApiError(502, "github_invalid_data", "Invalid repository identity.") from None
        return result

    def list_pull_requests(
        self, owner: str, name: str, limit: int
    ) -> tuple[list[GitHubPullRequest], bool]:
        owner, name = validate_repo_parts(owner, name)
        if not 1 <= limit <= 100:
            raise ApiError(422, "invalid_limit", "Limit must be between 1 and 100.")
        response = self._get(
            f"/repos/{owner}/{name}/pulls",
            {"state": "all", "sort": "updated", "direction": "desc", "per_page": limit, "page": 1},
        )
        try:
            raw = response.json()
            if not isinstance(raw, list) or len(raw) > limit:
                raise ValueError("Invalid or oversized list")
            records = [GitHubPullRequest.model_validate(item) for item in raw]
            if len({record.number for record in records}) != len(records):
                raise ValueError("Duplicate PR numbers")
            if any(record.updated_at.tzinfo is None or record.created_at.tzinfo is None for record in records):
                raise ValueError("Missing timestamp timezone")
        except (ValueError, ValidationError):
            raise ApiError(502, "github_invalid_data", "Invalid pull request metadata.") from None
        # Only report whether another page exists. Never fetch arbitrary Link URLs.
        return records, "next" in response.links



    def get_pull_request(self, owner: str, name: str, number: int) -> GitHubPullRequestDetail:
        owner, name = validate_repo_parts(owner, name)
        if number < 1:
            raise ApiError(422, "invalid_pr", "Pull request number must be positive.")
        response = self._get(f"/repos/{owner}/{name}/pulls/{number}")
        try:
            result = GitHubPullRequestDetail.model_validate(response.json())
            if result.number != number:
                raise ValueError("Wrong PR")
        except (ValueError, ValidationError):
            raise ApiError(502, "github_invalid_data", "Invalid pull request snapshot.") from None
        return result

    def list_changed_files(self, owner: str, name: str, number: int) -> tuple[list[GitHubChangedFile], bool]:
        owner, name = validate_repo_parts(owner, name)
        if number < 1:
            raise ApiError(422, "invalid_pr", "Pull request number must be positive.")
        response = self._get(
            f"/repos/{owner}/{name}/pulls/{number}/files",
            {"per_page": 100, "page": 1},
        )
        try:
            raw = response.json()
            if not isinstance(raw, list) or len(raw) > 100:
                raise ValueError("Invalid or oversized file list")
            files = [GitHubChangedFile.model_validate(item) for item in raw]
            if len({file.filename for file in files}) != len(files):
                raise ValueError("Duplicate paths")
        except (ValueError, ValidationError):
            raise ApiError(502, "github_invalid_data", "Invalid changed-file metadata.") from None
        return files, "next" in response.links

    def get_blob(self, owner: str, name: str, sha: str) -> bytes:
        owner, name = validate_repo_parts(owner, name)
        if re.fullmatch(SHA_PATTERN, sha) is None:
            raise ApiError(422, "invalid_blob_sha", "Invalid Git blob SHA.")
        response = self._get(f"/repos/{owner}/{name}/git/blobs/{sha}")
        try:
            blob = GitHubBlob.model_validate(response.json())
            if blob.size > MAX_SOURCE_BYTES:
                raise ApiError(422, "source_too_large", "Source exceeds the local byte limit.")
            encoded = "".join(blob.content.split())
            if len(encoded) > 4 * ((MAX_SOURCE_BYTES + 2) // 3):
                raise ApiError(422, "source_too_large", "Source exceeds the local byte limit.")
            content = base64.b64decode(encoded, validate=True)
            if len(content) != blob.size:
                raise ValueError("Blob size mismatch")
            # Check Git's object identity; no source content is logged or executed.
            body = f"blob {len(content)}".encode() + bytes([0]) + content
            digest = hashlib.sha1(body).hexdigest() if len(sha) == 40 else hashlib.sha256(body).hexdigest()
            if blob.sha.lower() != sha.lower() or digest != sha.lower():
                raise ValueError("Blob identity mismatch")
        except (ValueError, ValidationError, binascii.Error):
            raise ApiError(502, "github_invalid_blob", "Could not verify the Git blob.") from None
        return content


@contextmanager
def open_github_client() -> Iterator[GitHubClient]:
    # All requests use a fixed base host. Untrusted input only supplies path segments.
    with httpx.Client(
        base_url="https://api.github.com",
        timeout=httpx.Timeout(10.0, connect=5.0),
        follow_redirects=False,
        trust_env=False,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "Vindex-Local-Review",
        },
    ) as client:
        yield GitHubClient(client)


def get_github_client() -> Iterator[GitHubClient]:
    with open_github_client() as client:
        yield client
