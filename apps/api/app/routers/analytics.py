"""Repository-scoped latest-review aggregates and scan-group comparison."""
from uuid import UUID

from fastapi import APIRouter
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.models import Finding, PullRequest, Scan, ScanFile
from app.routers.scans import Db, require_scan
from app.services.repositories import require_repository

router=APIRouter(prefix="/analytics",tags=["Analytics"])
REVIEWABLE=("completed","partial")
SEVERITIES=("high","medium","low","info")
STATUSES=("open","accepted","dismissed","resolved")


def latest_scan_ids(repo_id):
    ranked=select(Scan.id.label("id"),func.row_number().over(
        partition_by=Scan.pr_id,order_by=(Scan.created_at.desc(),Scan.id.desc())
    ).label("position")).where(Scan.repo_id==repo_id,Scan.status.in_(REVIEWABLE)).subquery()
    return select(ranked.c.id).where(ranked.c.position==1)


@router.get("/repositories/{repo_id}")
def repo_analytics(repo_id: UUID,db: Db):
    require_repository(db,repo_id)
    latest=latest_scan_ids(repo_id)
    selected=Scan.id.in_(latest)
    counts=dict(db.execute(select(Scan.status,func.count()).where(selected).group_by(Scan.status)).all())
    severity=dict(db.execute(select(Finding.severity,func.count()).where(Finding.scan_id.in_(latest)).group_by(Finding.severity)).all())
    reviews=dict(db.execute(select(Finding.review_status,func.count()).where(Finding.scan_id.in_(latest)).group_by(Finding.review_status)).all())
    analyzed=db.scalar(select(func.count()).select_from(ScanFile).where(ScanFile.scan_id.in_(latest),ScanFile.analysis_state=="analyzed")) or 0
    skipped=db.scalar(select(func.coalesce(func.sum(Scan.skipped_count),0)).where(selected)) or 0
    rules=db.execute(select(Finding.rule_id,func.count().label("n")).where(Finding.scan_id.in_(latest)).group_by(Finding.rule_id).order_by(func.count().desc(),Finding.rule_id).limit(10)).all()
    paths=db.execute(select(ScanFile.path,func.count().label("n")).join(Finding,(Finding.file_id==ScanFile.id)&(Finding.scan_id==ScanFile.scan_id)).where(Finding.scan_id.in_(latest)).group_by(ScanFile.path).order_by(func.count().desc(),ScanFile.path).limit(10)).all()
    day=func.date(Scan.created_at)
    timeline=db.execute(select(day.label("day"),func.count()).where(Scan.repo_id==repo_id,Scan.status.in_(REVIEWABLE)).group_by(day).order_by(day.desc()).limit(30)).all()
    return {
        "repo_id":repo_id,"scope":"latest_completed_or_partial_scan_per_pr",
        "pull_requests":db.scalar(select(func.count()).select_from(PullRequest).where(PullRequest.repo_id==repo_id)) or 0,
        "reviewed_pull_requests":sum(counts.values()),"completed":counts.get("completed",0),"partial":counts.get("partial",0),
        "findings_by_severity":{key:severity.get(key,0) for key in SEVERITIES},
        "findings_by_review_status":{key:reviews.get(key,0) for key in STATUSES},
        "analyzed_files":analyzed,"skipped_files":skipped,"coverage_ratio":analyzed/(analyzed+skipped) if analyzed+skipped else None,
        "top_rules":[{"key":key,"count":n} for key,n in rules],
        "top_files":[{"key":key,"count":n} for key,n in paths],
        "activity_days":[{"day":str(d),"scans":n} for d,n in reversed(timeline)],
        "note":"Most recent reviewable scan per PR, not necessarily current GitHub head. Activity counts all reviewable scans, not deduplicated. Partial scans may hide findings.",
    }


def _groups(db: Session,scan_id: UUID):
    rows=db.execute(select(ScanFile.path,Finding.rule_id,Finding.severity,func.count())
                    .join(ScanFile,(Finding.file_id==ScanFile.id)&(Finding.scan_id==ScanFile.scan_id))
                    .where(Finding.scan_id==scan_id).group_by(ScanFile.path,Finding.rule_id,Finding.severity)
                    .order_by(ScanFile.path,Finding.rule_id,Finding.severity).limit(1001)).all()
    if len(rows)>1000:
        raise ApiError(409,"comparison_limit","Too many finding groups for comparison.")
    return {(path,rule,severity):count for path,rule,severity,count in rows}


@router.get("/compare")
def compare_scans(before_scan_id: UUID,after_scan_id: UUID,db: Db):
    before,after=(require_scan(db,id) for id in (before_scan_id,after_scan_id))
    if before.id==after.id or before.repo_id!=after.repo_id or before.pr_id!=after.pr_id:
        raise ApiError(422,"invalid_comparison","Choose two distinct scans for the same repository and PR.")
    if before.status not in REVIEWABLE or after.status not in REVIEWABLE:
        raise ApiError(409,"comparison_not_ready","Both scans must be completed or partial.")
    a,b=_groups(db,before.id),_groups(db,after.id)
    groups=[{"path":path,"rule_id":rule,"severity":severity,"before":a.get(key,0),"after":b.get(key,0),"delta":b.get(key,0)-a.get(key,0)}
            for key in sorted(set(a)|set(b)) for path,rule,severity in [key]]
    groups.sort(key=lambda g:(-abs(g["delta"]),g["path"],g["rule_id"],g["severity"]))
    return {
        "before_scan_id":before.id,"after_scan_id":after.id,"repo_id":before.repo_id,"pr_id":before.pr_id,
        "before_status":before.status,"after_status":after.status,"before_head_sha":before.head_sha,"after_head_sha":after.head_sha,
        "before_findings":sum(a.values()),"after_findings":sum(b.values()),
        "delta":sum(b.values())-sum(a.values()),"groups":groups,
        "warning":"Counts grouped by path, rule and severity. A decrease is not proof that individual defects were resolved. Different coverage/configuration and renames affect counts."
                  + (" At least one scan is partial." if "partial" in (before.status,after.status) else ""),
    }
