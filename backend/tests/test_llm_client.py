"""Client LiteLLM : retry borné sur sortie non conforme, garde anti-image sur alias texte,
journalisation ai_call_log."""

import json

import pytest
from sqlalchemy import select

from app.db.models import AiCallLog, AiFunction
from app.llm.client import LlmClient, LlmError
from app.schemas.extraction import RecipeExtraction

VALID = {
    "title": "Salade de tomates",
    "dish_type": "starter",
    "ingredients": [
        {"original_label": "4 tomates", "canonical_name": "tomate", "quantity": 4, "unit": "piece"}
    ],
    "steps": [{"position": 1, "instruction": "Couper les tomates."}],
}


def _completion(content=None, tool_args=None):
    message = {"role": "assistant"}
    if tool_args is not None:
        message["tool_calls"] = [
            {"id": "1", "type": "function",
             "function": {"name": "emit_result", "arguments": json.dumps(tool_args)}}
        ]
        message["content"] = None
    else:
        message["content"] = content
    return {
        "choices": [{"message": message}],
        "usage": {"prompt_tokens": 100, "completion_tokens": 50},
    }


def test_tool_call_path(httpx_mock, db, database):
    httpx_mock.add_response(json=_completion(tool_args=VALID))
    result = LlmClient().structured_call(
        function=AiFunction.extraction,
        schema=RecipeExtraction,
        messages=[{"role": "user", "content": "extrais"}],
        db=db,
    )
    assert result.title == "Salade de tomates"
    log = db.scalars(select(AiCallLog).order_by(AiCallLog.id.desc())).first()
    assert log is not None and log.error is None and log.tokens_in == 100


def test_retry_then_success(httpx_mock, db):
    httpx_mock.add_response(json=_completion(content="pas du json"))
    httpx_mock.add_response(json=_completion(content=json.dumps(VALID)))
    result = LlmClient().structured_call(
        function=AiFunction.extraction,
        schema=RecipeExtraction,
        messages=[{"role": "user", "content": "extrais"}],
        db=db,
    )
    assert result.title == "Salade de tomates"
    # La 2ᵉ requête contient le message d'erreur renvoyé au modèle.
    second = json.loads(httpx_mock.get_requests()[1].content)
    assert "non conforme" in second["messages"][-1]["content"]


def test_bounded_retries_then_explicit_failure(httpx_mock, db):
    for _ in range(3):  # llm_max_retries=2 → 3 tentatives
        httpx_mock.add_response(json=_completion(content="{}"))
    with pytest.raises(LlmError, match="tentatives"):
        LlmClient().structured_call(
            function=AiFunction.extraction,
            schema=RecipeExtraction,
            messages=[{"role": "user", "content": "extrais"}],
            db=db,
        )
    log = db.scalars(select(AiCallLog).order_by(AiCallLog.id.desc())).first()
    assert log is not None and log.error is not None


def test_image_never_routed_to_text_alias(db):
    messages = [
        {"role": "user", "content": [
            {"type": "text", "text": "extrais"},
            {"type": "image_url", "image_url": {"url": "data:image/png;base64,xxxx"}},
        ]}
    ]
    with pytest.raises(LlmError, match="alias texte"):
        LlmClient().structured_call(
            function=AiFunction.extraction,
            schema=RecipeExtraction,
            messages=messages,
        )


def test_unit_normalization():
    ext = RecipeExtraction.model_validate(
        {
            **VALID,
            "ingredients": [
                {"original_label": "2 c.à.s d'huile", "canonical_name": "huile d'olive",
                 "quantity": 2, "unit": "c.à.s"},
                {"original_label": "1 gousse d'ail", "canonical_name": "ail",
                 "quantity": 1, "unit": "gousse"},
                {"original_label": "poivre", "canonical_name": "poivre", "unit": "au goût"},
            ],
        }
    )
    assert [i.unit for i in ext.ingredients] == ["tbsp", "clove", "none"]
