from fastapi import FastAPI

app = FastAPI(
    title="Vindex",
    description="Intelligent Code Review and Repository Intelligence",
    version="0.1.0",
)


@app.get("/health")
def health_check():
    return {"status": "healthy", "service": "vindex-api"}
