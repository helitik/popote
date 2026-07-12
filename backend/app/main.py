from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.api import admin, household, library, members
from app.config import get_settings

app = FastAPI(title="Popote API", docs_url="/api/docs", openapi_url="/api/openapi.json")

settings = get_settings()
settings.media_dir.mkdir(parents=True, exist_ok=True)
app.mount("/media", StaticFiles(directory=settings.media_dir), name="media")

app.include_router(household.router, prefix="/api")
app.include_router(members.router, prefix="/api")
app.include_router(library.router, prefix="/api")
app.include_router(admin.router, prefix="/api")


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}
