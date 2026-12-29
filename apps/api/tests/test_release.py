"""Release-level guardrails independent of live services."""
import argparse
import json

import httpx
import pytest

from packages.rag import generation
from scripts.smoke_live import validate_base, check, CheckFailed


def test_live_base_loopback_only():
    assert validate_base("http://127.0.0.1:8080/") == "http://127.0.0.1:8080"
    for url in ("https://example.com:8000", "http://localhost:8000/api",
                "http://user@localhost:8000", "http://127.0.0.1:8000?token=x"):
        with pytest.raises(argparse.ArgumentTypeError):
            validate_base(url)


def test_demo_cannot_be_reported_as_live():
    def respond(request):
        assert request.url.path == "/api/v1/auth/status"
        return httpx.Response(200, json={"demo_mode": True, "enabled": False, "authenticated": True})
    with httpx.Client(base_url="http://127.0.0.1:8000", transport=httpx.MockTransport(respond)) as client:
        with pytest.raises(CheckFailed, match="fixture demo"):
            check(client, argparse.Namespace(allow_demo=False))


def test_smoke_health_only_does_not_write(capsys):
    def respond(request):
        assert request.method == "GET"
        return httpx.Response(200,json={"status":"healthy" if request.url.path=="/health" else "ready"})
    with httpx.Client(base_url="http://127.0.0.1:8000", transport=httpx.MockTransport(respond)) as client:
        check(client,argparse.Namespace(allow_demo=False, repository=None))
    assert "worker execution, GitHub and Ollama are NOT validated" in capsys.readouterr().out


@pytest.mark.parametrize("citations, valid", [(["E1","G1"],True),(["E1","X"],False),(["E1","G1","X"],False)])
def test_local_ollama_http_adapter(monkeypatch, citations, valid):
    original = httpx.Client
    facts = [{"id":"E1","type":"finding","rule":"PY-001"},{"id":"G1","type":"guidance","text":"Review the evidence."}]
    calls = []
    def respond(request):
        calls.append(request)
        assert str(request.url) == "http://127.0.0.1:11434/api/chat"
        assert request.method == "POST"
        payload = json.loads(request.content)
        assert payload["stream"] is False
        assert json.loads(payload["messages"][1]["content"]) == {"facts":facts}
        assert "secret" not in request.content.decode()
        return httpx.Response(200,json={"message":{"content":json.dumps({
            "summary":"Review this finding", "explanation":"Check the evidence.",
            "suggested_test":"Verify expected behavior.", "citations":citations,
        })}})
    monkeypatch.setattr(generation.httpx,"Client",lambda **kwargs: original(transport=httpx.MockTransport(respond),**kwargs))
    if valid:
        result = generation.generate_local_model("demo:local",facts)
        assert result.citations == citations
    else:
        with pytest.raises(generation.GenerationUnavailable, match="invalid_model_citations"):
            generation.generate_local_model("demo:local",facts)
    assert len(calls) == 1


def test_normal_auth_response_not_demo(client):
    assert client.get("/api/v1/auth/status").json()["demo_mode"] is False
