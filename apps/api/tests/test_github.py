import pytest

from app.core.errors import ApiError
from app.services.github import parse_github_url


@pytest.mark.parametrize("url,parts", [
    ("https://github.com/example/review-demo", ("example", "review-demo")),
    ("https://github.com/Example/review-demo.git", ("Example", "review-demo")),
    ("https://github.com/example/review-demo/", ("example", "review-demo")),
])
def test_valid_url(url, parts):
    assert parse_github_url(url) == parts


@pytest.mark.parametrize("url", [
    "http://github.com/example/repo",
    "https://github.com.evil.test/example/repo",
    "https://github.com@example.test/example/repo",
    "https://github.com:443/example/repo",
    "https://github.com/example/../other",
    "https://github.com/example/..",
    "https://github.com/example/%2e%2e",
    "https://github.com/example/repo?x=1",
    "https://github.com/example/repo#ref",
    "https://127.0.0.1/private",
])
def test_reject_untrusted_url(url):
    with pytest.raises(ApiError) as exc:
        parse_github_url(url)
    assert exc.value.status_code == 422


def test_rejected_url_makes_no_http_request(client, mock_github):
    res = client.post("/api/v1/repositories", json={"url": "https://example.test/repo"})
    assert res.status_code == 422
    assert mock_github.requests == []


@pytest.mark.parametrize("status,headers,expected,code", [
    (404, {}, 404, "github_not_found"),
    (403, {"x-ratelimit-remaining": "0"}, 429, "github_rate_limit"),
    (429, {}, 429, "github_rate_limit"),
    (403, {}, 403, "github_access_denied"),
    (500, {}, 502, "github_bad_response"),
    (302, {"location": "https://example.test/"}, 502, "github_bad_response"),
])
def test_provider_failure(client, mock_github, status, headers, expected, code):
    mock_github.repo_status = status
    mock_github.headers = headers
    result = client.post(
        "/api/v1/repositories", json={"url": "https://github.com/example/review-demo"}
    )
    assert result.status_code == expected
    assert result.json()["error"]["code"] == code
    assert len(mock_github.requests) == 1


def test_timeout(client, mock_github):
    mock_github.timeout = True
    result = client.post("/api/v1/repositories", json={"url": "https://github.com/example/review-demo"})
    assert result.status_code == 504


def test_private_repo_blocked(client, mock_github):
    mock_github.repository["private"] = True
    result = client.post("/api/v1/repositories", json={"url": "https://github.com/example/review-demo"})
    assert result.status_code == 403
    assert client.get("/api/v1/repositories").json()["total"] == 0


def test_malformed_provider_data(client, mock_github):
    del mock_github.repository["private"]
    result = client.post("/api/v1/repositories", json={"url": "https://github.com/example/review-demo"})
    assert result.status_code == 502


def test_compressed_provider_response_is_not_decoded_twice():
    import gzip
    import json
    import httpx
    from app.services.github import GitHubClient
    from conftest import sample_repository

    body = gzip.compress(json.dumps(sample_repository()).encode())
    def handle(request):
        return httpx.Response(200, content=body, headers={"Content-Encoding": "gzip"})

    with httpx.Client(base_url="https://api.github.com", transport=httpx.MockTransport(handle)) as http:
        assert GitHubClient(http).get_repository("example", "review-demo").id == 123
