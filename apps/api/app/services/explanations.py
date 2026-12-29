"""Scope retrieved evidence to the exact finding's scan + verified blob."""
from pathlib import PurePosixPath
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import ApiError
from app.models import Finding, Scan, ScanFile, ScanContextChunk
from packages.ml.features import is_test_path
from packages.rag.chunks import CONTEXT_SCHEMA
from packages.rag.knowledge import KNOWLEDGE_VERSION, retrieve_guidance, tokens
from packages.rag.generation import PROMPT_VERSION, GenerationUnavailable, generate_local_model


def require_finding(db: Session, finding_id: UUID) -> Finding:
    finding = db.get(Finding, finding_id)
    if finding is None:
        raise ApiError(404, "finding_not_found", "Finding not found.")
    return finding


def _related_tests(db, scan, file):
    stem = PurePosixPath(file.path).stem.lower()
    terms = set(tokens(stem.replace("test_", "").replace("_test", ""))) - {"test", "tests", "py"}
    if not terms:
        return []
    rows = db.scalars(select(ScanFile).where(ScanFile.scan_id == scan.id).order_by(ScanFile.path).limit(100)).all()
    candidates = []
    for row in rows:
        if row.id == file.id or not is_test_path(row.path):
            continue
        match = len(terms & set(tokens(PurePosixPath(row.path).stem)))
        if match:
            candidates.append((match,row))
    return [r for _,r in sorted(candidates,key=lambda v:(-v[0],v[1].path))[:2]]


def explain_finding(db: Session, finding_id: UUID, mode: str = "grounded") -> dict:
    finding = require_finding(db, finding_id)
    scan = db.get(Scan, finding.scan_id)
    file = db.get(ScanFile, finding.file_id)
    if scan is None or file is None or file.scan_id != scan.id or scan.status not in ("completed", "partial"):
        raise ApiError(409,"insufficient_evidence","Finding does not have a persisted reviewable snapshot.")
    scan_id = scan.id
    guidance, _ = retrieve_guidance(finding.rule_id, finding.category+" "+finding.message)
    sources = [{
        "id":"E1","kind":"finding","title":f"{finding.rule_id} static finding",
        "text":finding.message,"path":file.path,"start_line":finding.start_line,
        "end_line":finding.end_line,"reference":finding.evidence_ref,
    }]
    # Structure is allowed only for the exact file/blob and intersecting finding span.
    expected_blob = (finding.evidence_ref or "").removeprefix("blob:")
    chunks = db.scalars(
        select(ScanContextChunk).where(
            ScanContextChunk.scan_id==scan.id, ScanContextChunk.file_id==file.id,
            ScanContextChunk.blob_sha==expected_blob, ScanContextChunk.schema_version==CONTEXT_SCHEMA,
            ScanContextChunk.start_line<=finding.end_line, ScanContextChunk.end_line>=finding.start_line,
        ).order_by((ScanContextChunk.end_line-ScanContextChunk.start_line), ScanContextChunk.start_line, ScanContextChunk.id).limit(3)
    ).all()
    for index,chunk in enumerate(chunks,2):
        sources.append({
            "id":f"E{index}","kind":"structural","title":chunk.kind.replace("_"," ").title(),
            "text":f"Verified Python {chunk.kind.replace('_',' ')} range with {chunk.changed_lines} added line(s).",
            "path":file.path,"start_line":chunk.start_line,"end_line":chunk.end_line,"reference":"blob:"+chunk.blob_sha,
        })
    tests = _related_tests(db,scan,file)
    for index,test in enumerate(tests,1):
        sources.append({
            "id":f"T{index}","kind":"test_metadata","title":"Possibly related changed test",
            "text":"Matched test filename in this scan; its behavior and coverage are not established.",
            "path":test.path,"start_line":None,"end_line":None,"reference":None,
        })
    sources.append({
        "id":"G1","kind":"guidance","title":guidance.title,
        "text":guidance.text+" "+guidance.check,"path":None,"start_line":None,"end_line":None,
        "reference":f"{KNOWLEDGE_VERSION}:{guidance.rule_id}",
    })
    warnings = ["Advisory explanation. Verify the actual snapshot and behavior; no source snippets or patches are generated."]
    if not chunks:
        warnings.append("No structural chunks for this finding. Older scans retain metadata-only evidence; rescan to collect structure.")
    if scan.status == "partial":
        warnings.append("Partial scan: other changed files may not have been analyzed.")
    summary = guidance.title
    explanation = guidance.text+" "+guidance.check
    suggested_test = guidance.test
    citations = ["E1",*(source["id"] for source in sources if source["kind"]=="structural"),"G1"]
    generation_status = "grounded_template"
    provider = None
    if mode == "ollama":
        if not settings.rag_enable_ollama:
            warnings.append("Optional local model is disabled; showing original evidence-grounded guidance.")
            generation_status = "local_model_disabled"
        else:
            # No filenames, messages, code, review notes, repo identities or raw user data enter the model prompt.
            facts = [
                {"id":"E1","type":"finding","rule":guidance.rule_id,"severity":finding.severity,
                 "line_span":finding.end_line-finding.start_line+1},
                *[{"id":f"E{i}","type":"structure","kind":c.kind,"span":c.end_line-c.start_line+1,
                   "added_lines":c.changed_lines} for i,c in enumerate(chunks,2)],
                *[{"id":f"T{i}","type":"test_metadata","description":"A possibly related changed test path exists; behavior unknown."}
                  for i,_ in enumerate(tests,1)],
                {"id":"G1","type":"guidance","text":guidance.text,"review_check":guidance.check,"suggested_test":guidance.test},
            ]
            # Release the read transaction before waiting on the model.
            db.rollback()
            try:
                generated = generate_local_model(settings.rag_ollama_model, facts)
                summary,explanation,suggested_test,citations = generated.summary,generated.explanation,generated.suggested_test,generated.citations
                generation_status = "local_llm_generated"
                provider = settings.rag_ollama_model
                warnings.append("Optional LLM output is schema- and citation-checked, not independently proven. Review before acting.")
            except GenerationUnavailable as exc:
                generation_status = str(exc)
                warnings.append("Optional local model could not provide a valid result; showing evidence-grounded guidance.")
    # Materialize values before rollback expires ORM instances (if generation requested).
    return {
        "finding_id":finding_id,"scan_id":scan_id,"scope":"same_scan_file_and_blob",
        "context_schema":CONTEXT_SCHEMA,"knowledge_version":KNOWLEDGE_VERSION,
        "prompt_version":PROMPT_VERSION,"requested_mode":mode,"generation_status":generation_status,
        "model":provider,"summary":summary,"explanation":explanation,"suggested_test":suggested_test,
        "citations":citations,"sources":sources,"warnings":warnings,
        "status":"needs_human_review","patch_preview":None,
    }
