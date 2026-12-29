from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import settings
from app.core.database import engine
from app.core.errors import ApiError
from app.core.access import Credentials, authorized, enabled, require_access
from app.routers.findings import router as findings_router
from app.routers.repositories import router as repositories_router
from app.routers.scans import router as scans_router
from app.routers.ml import router as ml_router
from app.routers.dashboard import router as dashboard_router
from app.routers.reports import router as reports_router
from app.routers.analytics import router as analytics_router

app = FastAPI(
    title=settings.app_name,
    description="Intelligent Code Review and Repository Intelligence",
    version=settings.app_version,
)
app.include_router(repositories_router, prefix="/api/v1", dependencies=[Depends(require_access)])
app.include_router(scans_router, prefix="/api/v1", dependencies=[Depends(require_access)])
app.include_router(findings_router, prefix="/api/v1", dependencies=[Depends(require_access)])
app.include_router(ml_router, prefix="/api/v1", dependencies=[Depends(require_access)])
app.include_router(dashboard_router, prefix="/api/v1", dependencies=[Depends(require_access)])
app.include_router(reports_router, prefix="/api/v1", dependencies=[Depends(require_access)])
app.include_router(analytics_router, prefix="/api/v1", dependencies=[Depends(require_access)])


@app.get("/api/v1/auth/status",tags=["Access"])
def access_status(credentials: Credentials):
    return {"enabled":enabled(),"authenticated":authorized(credentials),"ollama_enabled":settings.rag_enable_ollama,"demo_mode":bool(getattr(app.state,"demo_mode",False))}



@app.exception_handler(ApiError)
async def handle_api_error(request: Request, exc: ApiError):
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": {"code": exc.code, "message": exc.message}},
    )


@app.get("/health")
def health_check():
    return {"status": "healthy", "service": "vindex-api"}


@app.get("/ready")
def readiness_check():
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError:
        raise HTTPException(status_code=503, detail="Database unavailable") from None
    return {"status": "ready", "database": "connected"}
