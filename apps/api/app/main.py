from fastapi import FastAPI
from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.core.database import engine

app = FastAPI(
    title="Vindex",
    description="Intelligent Code Review and Repository Intelligence",
    version="0.1.0",
)


@app.get("/health")
def health_check():
    return {"status": "healthy", "service": "vindex-api"}


@app.get("/ready")
def readiness_check():
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))

        return {"status": "ready", "database": "connected"}

    except SQLAlchemyError:
        raise HTTPException(status_code=503, detail="Database unavailable")
