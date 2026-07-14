"""Admin : test LLM de bout en bout, journal `ai_call_log`, suivi des jobs."""

import base64
import datetime as dt

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.base import get_db
from app.db.models import AiCallLog, AiFunction
from app.llm.client import LlmClient
from app.llm.prompts import EXTRACTION_PROMPT_VERSION, EXTRACTION_SYSTEM
from app.schemas.extraction import RecipeExtraction
from app.services.jobs import runner

router = APIRouter(tags=["admin"])

TEST_BRIEF = (
    "Salade de tomates du jardin : 4 tomates mûres coupées en quartiers, "
    "un filet d'huile d'olive, quelques feuilles de basilic, sel. "
    "Servir frais, en entrée pour 2 personnes."
)


class AiCallOut(BaseModel):
    id: int
    function: str
    model: str
    prompt_version: str | None
    error: str | None
    tokens_in: int | None
    tokens_out: int | None
    latency_ms: int | None
    created_at: dt.datetime


@router.get("/admin/ai-calls", response_model=list[AiCallOut])
def list_ai_calls(limit: int = Query(default=20, ge=1, le=100), db: Session = Depends(get_db)):
    rows = db.scalars(select(AiCallLog).order_by(AiCallLog.id.desc()).limit(limit)).all()
    return [
        AiCallOut(
            id=r.id,
            function=r.function.value,
            model=r.model,
            prompt_version=r.prompt_version,
            error=r.error,
            tokens_in=r.tokens_in,
            tokens_out=r.tokens_out,
            latency_ms=r.latency_ms,
            created_at=r.created_at,
        )
        for r in rows
    ]


class JobOut(BaseModel):
    id: int
    kind: str
    label: str
    recipe_id: int | None
    status: str
    done: int
    total: int
    errors: list[str]
    created_at: dt.datetime
    started_at: dt.datetime | None
    finished_at: dt.datetime | None


@router.get("/admin/jobs", response_model=list[JobOut])
def list_jobs():
    """Jobs in-process (pipeline recette, régénération batch) — plus récents d'abord."""
    return [JobOut(**vars(j)) for j in runner.jobs()]


@router.post("/admin/llm-test")
def llm_test(db: Session = Depends(get_db)) -> dict:
    """Extraction réelle d'un mini-brief : valide la chaîne structured output + journal."""
    client = LlmClient()
    result = client.structured_call(
        function=AiFunction.extraction,
        schema=RecipeExtraction,
        messages=[
            {"role": "system", "content": EXTRACTION_SYSTEM},
            {"role": "user", "content": f"Extrais cette recette :\n\n{TEST_BRIEF}"},
        ],
        prompt_version=EXTRACTION_PROMPT_VERSION,
        db=db,
    )
    return {"ok": True, "model": get_settings().litellm_model_text, "title": result.title}


def llm_test_image(db: Session, image_path: str) -> dict:
    """Test vision (CLI) : extraction d'une image locale via l'alias multimodal."""
    settings = get_settings()
    raw = base64.b64encode(open(image_path, "rb").read()).decode()
    client = LlmClient()
    result = client.structured_call(
        function=AiFunction.extraction,
        schema=RecipeExtraction,
        messages=[
            {"role": "system", "content": EXTRACTION_SYSTEM},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "Extrais la recette visible sur cette image."},
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:image/png;base64,{raw}"},
                    },
                ],
            },
        ],
        model=settings.litellm_model_image,
        prompt_version=EXTRACTION_PROMPT_VERSION,
        db=db,
        use_tool=False,
    )
    return {"ok": True, "model": settings.litellm_model_image, "title": result.title}
