from uuid import UUID, uuid4
import json

import pytest
from pydantic import SecretStr
from sqlalchemy import select, func, delete
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import ScanContextChunk, Finding, Scan, ScanFile, FindingReviewEvent, Repository
from packages.rag.chunks import structural_chunks
from packages.rag.generation import GenerationUnavailable, GeneratedExplanation
from packages.rag.knowledge import retrieve_guidance
from test_scanner import scan_setup  # noqa: F401


def submit(client,scan_setup,**kwargs):
    payload,_=scan_setup
    result=client.post("/api/v1/scans",json={**payload,**kwargs})
    assert result.status_code==202,result.text
    scan=result.json()
    assert scan["status"]=="completed"
    finding=client.get(f"/api/v1/scans/{scan['id']}/findings").json()["items"][0]
    return scan,finding


def test_structural_chunks_no_source_or_identifiers():
    source="def hidden_identifier():\n    password = 'very-private-fixture'\n    return 1\n"
    chunks=structural_chunks(source,{2})
    assert {(c.kind,c.start_line,c.end_line,c.changed_lines) for c in chunks}=={("module",1,3,1),("function",1,3,1)}
    assert "very-private-fixture" not in repr(chunks)
    assert "hidden_identifier" not in repr(chunks)


def test_exact_rule_and_unknown_guidance():
    known,_=retrieve_guidance("PY-002","credential-like string")
    assert known.rule_id=="PY-002"
    unknown,_=retrieve_guidance("UNKNOWN","credential-like string")
    assert unknown.rule_id=="GENERIC"


def test_context_retrieval_persists_structural_facts_only(client,scan_setup,db_engine):
    scan,finding=submit(client,scan_setup)
    with Session(db_engine) as db:
        rows=db.scalars(select(ScanContextChunk).where(ScanContextChunk.scan_id==UUID(scan["id"]))).all()
        assert rows and all(row.kind=="module" for row in rows)
        assert rows[0].blob_sha==finding["evidence_ref"].split(":")[1]
    response=client.post(f"/api/v1/findings/{finding['id']}/explanation",json={"mode":"grounded"})
    assert response.status_code==200,response.text
    body=response.json()
    assert body["generation_status"]=="grounded_template"
    assert body["scan_id"]==scan["id"]
    assert "E1" in body["citations"] and "G1" in body["citations"]
    assert any(source["kind"]=="structural" for source in body["sources"])
    assert body["patch_preview"] is None
    assert "synthetic-only-fixture" not in response.text


def test_old_context_fallback_and_no_cross_scan_retrieval(client,scan_setup,db_engine):
    first,finding=submit(client,scan_setup)
    second,_=submit(client,scan_setup,max_python_files=3)
    with Session(db_engine) as db:
        db.execute(delete(ScanContextChunk).where(ScanContextChunk.scan_id==UUID(first["id"])))
        db.commit()
        assert db.scalar(select(func.count()).select_from(ScanContextChunk).where(ScanContextChunk.scan_id==UUID(second["id"])))>0
    result=client.post(f"/api/v1/findings/{finding['id']}/explanation",json={}).json()
    assert all(source["kind"]!="structural" for source in result["sources"])
    assert any("Older scans" in warning for warning in result["warnings"])


def test_ollama_disabled_by_default(client,scan_setup,monkeypatch):
    monkeypatch.setattr(settings,"rag_enable_ollama",False)
    _,finding=submit(client,scan_setup)
    result=client.post(f"/api/v1/findings/{finding['id']}/explanation",json={"mode":"ollama"}).json()
    assert result["generation_status"]=="local_model_disabled"
    assert result["model"] is None


def test_ollama_fallback_and_redacted_facts(client,scan_setup,monkeypatch):
    from app.services import explanations
    monkeypatch.setattr(settings,"rag_enable_ollama",True)
    _,finding=submit(client,scan_setup)
    def unavailable(model,facts):
        text=json.dumps(facts)
        assert "review.py" not in text
        assert "synthetic-only-fixture" not in text
        assert "example/review-demo" not in text
        raise GenerationUnavailable("local_model_unavailable")
    monkeypatch.setattr(explanations,"generate_local_model",unavailable)
    result=client.post(f"/api/v1/findings/{finding['id']}/explanation",json={"mode":"ollama"}).json()
    assert result["generation_status"]=="local_model_unavailable"
    assert result["summary"]
    def available(model,facts):
        return GeneratedExplanation(summary="Review this pattern",explanation="Check the actual behavior.",suggested_test="Test failure behavior.",citations=["E1","G1"])
    monkeypatch.setattr(explanations,"generate_local_model",available)
    result=client.post(f"/api/v1/findings/{finding['id']}/explanation",json={"mode":"ollama"}).json()
    assert result["generation_status"]=="local_llm_generated" and result["summary"]=="Review this pattern"


def test_review_status_and_audit_conflict(client,scan_setup):
    scan,finding=submit(client,scan_setup)
    url=f"/api/v1/findings/{finding['id']}"
    assert client.patch(url+"/review",json={"expected_status":"open","status":"dismissed"}).status_code==422
    response=client.patch(url+"/review",json={"expected_status":"open","status":"accepted","note":"Confirmed for follow-up."})
    assert response.status_code==200 and response.json()["review_status"]=="accepted"
    assert client.patch(url+"/review",json={"expected_status":"open","status":"resolved","note":"Reviewed"}).status_code==409
    result=client.get(url+"/review-history").json()
    assert result["total"]==1 and result["items"][0]["previous_status"]=="open"
    assert result["items"][0]["new_status"]=="accepted"
    assert client.get(f"/api/v1/scans/{scan['id']}/findings").json()["items"][0]["review_status"]=="accepted"


def test_local_access_gate(client,monkeypatch):
    key="test-only-access-key-abcdefghijklmnopqrstuvwxyz"
    monkeypatch.setattr(settings,"vindex_access_key",SecretStr(key))
    assert client.get("/health").status_code==200
    assert client.get("/api/v1/auth/status").json()["authenticated"] is False
    for path in ("/repositories","/scans","/models","/dashboard/summary","/analytics/repositories/"+str(uuid4())):
        assert client.get("/api/v1"+path).status_code==401
    assert client.post("/api/v1/repositories",json={"url":"https://github.com/example/demo"}).status_code==401
    assert client.get("/api/v1/repositories",headers={"Authorization":"Bearer incorrect"}).status_code==401
    headers={"Authorization":"Bearer "+key}
    assert client.get("/api/v1/auth/status",headers=headers).json()["authenticated"] is True
    assert client.get("/api/v1/repositories",headers=headers).status_code==200
    assert key not in client.get("/api/v1/auth/status",headers=headers).text


def test_analytics_deduplicates_pr_and_compares_counts(client,scan_setup,db_engine):
    first,finding=submit(client,scan_setup)
    second,_=submit(client,scan_setup,max_python_files=4)
    repo=first["repo_id"]
    summary=client.get(f"/api/v1/analytics/repositories/{repo}").json()
    assert summary["reviewed_pull_requests"]==1
    assert sum(summary["findings_by_severity"].values())==2
    assert summary["coverage_ratio"]==1
    assert sum(row["scans"] for row in summary["activity_days"])==2
    response=client.get(f"/api/v1/analytics/compare?before_scan_id={first['id']}&after_scan_id={second['id']}")
    assert response.status_code==200,response.text
    result=response.json()
    assert result["before_findings"]==result["after_findings"]==2
    assert result["delta"]==0
    assert all(group["delta"]==0 for group in result["groups"])
    assert client.get(f"/api/v1/analytics/compare?before_scan_id={first['id']}&after_scan_id={first['id']}").status_code==422


def test_invalid_finding_and_analytics_repository(client):
    assert client.post(f"/api/v1/findings/{uuid4()}/explanation",json={}).status_code==404
    assert client.get(f"/api/v1/analytics/repositories/{uuid4()}").status_code==404
