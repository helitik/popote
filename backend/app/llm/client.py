"""Client LiteLLM (endpoint OpenAI-compatible) — structured output avec retry borné.

Contraintes constatées sur l'alias texte (DeepSeek v4 flash, thinking — docs/04) :
- PAS de `tool_choice` forcé, PAS de `response_format: json_schema` (refusés) ;
- deux voies valides : `tool_choice: "auto"` avec l'outil décrit, ou
  `response_format: {"type": "json_object"}` ;
- `max_tokens` généreux (le thinking consomme des tokens de sortie) ;
- l'alias texte IGNORE les images en silence → tout appel avec image passe par
  `settings.litellm_model_image`, jamais par défaut.

La validation Pydantic est le filet : non-conformité → l'erreur repart au modèle,
retry borné, puis échec explicite. Chaque appel est journalisé dans `ai_call_log`.
"""

from __future__ import annotations

import json
import re
import time
from typing import Any, TypeVar

import httpx
from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import AiCallLog, AiFunction

T = TypeVar("T", bound=BaseModel)


class LlmError(RuntimeError):
    pass


def _strip_images_for_log(messages: list[dict]) -> list[dict]:
    """Le journal ne stocke jamais les images base64 (volumétrie) — un marqueur suffit."""
    out = []
    for m in messages:
        content = m.get("content")
        if isinstance(content, list):
            parts = []
            for p in content:
                if p.get("type") == "image_url":
                    url = p.get("image_url", {}).get("url", "")
                    marker = f"<image {len(url)} chars>"
                    parts.append({"type": "image_url", "image_url": {"url": marker}})
                else:
                    parts.append(p)
            out.append({**m, "content": parts})
        else:
            out.append(m)
    return out


def _extract_json(text: str) -> str:
    """Isole l'objet JSON d'une réponse (défense contre les clôtures ```json)."""
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    if fence:
        return fence.group(1)
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        return text[start : end + 1]
    return text


class LlmClient:
    def __init__(self, base_url: str | None = None, api_key: str | None = None):
        s = get_settings()
        self.settings = s
        self.base_url = (base_url or s.litellm_base_url).rstrip("/")
        self.api_key = api_key or s.litellm_api_key
        self._http = httpx.Client(
            base_url=self.base_url,
            headers={"Authorization": f"Bearer {self.api_key}"},
            timeout=s.llm_timeout_s,
        )

    # ── Appel structuré ──────────────────────────────────────────────────

    def structured_call(
        self,
        *,
        function: AiFunction,
        schema: type[T],
        messages: list[dict],
        model: str | None = None,
        prompt_version: str | None = None,
        db: Session | None = None,
        use_tool: bool = True,
        max_tokens: int | None = None,
    ) -> T:
        """Appelle le modèle et retourne une instance validée de `schema`.

        `use_tool=True` : outil décrit + tool_choice "auto" (voie préférée).
        `use_tool=False` : response_format json_object (voie de repli, utile vision).
        """
        s = self.settings
        model = model or s.litellm_model_text
        has_image = any(
            isinstance(m.get("content"), list)
            and any(p.get("type") == "image_url" for p in m["content"])
            for m in messages
        )
        if has_image and model == s.litellm_model_text:
            raise LlmError(
                "Appel avec image routé vers l'alias texte — utiliser litellm_model_image"
            )

        work_messages = list(messages)
        if not use_tool:
            # En json_object, rien n'impose le schéma : on l'énonce explicitement.
            schema_msg = (
                "Réponds UNIQUEMENT avec un objet JSON conforme à ce schéma JSON Schema "
                "(noms de champs EXACTS) :\n"
                + json.dumps(schema.model_json_schema(), ensure_ascii=False)
            )
            work_messages = [{"role": "system", "content": schema_msg}, *work_messages]
        last_error: str | None = None
        start = time.monotonic()
        tokens_in = tokens_out = None
        raw_output: dict | None = None
        try:
            for _attempt in range(s.llm_max_retries + 1):
                payload: dict[str, Any] = {
                    "model": model,
                    "messages": work_messages,
                    "max_tokens": max_tokens or s.llm_max_tokens,
                }
                if use_tool:
                    payload["tools"] = [
                        {
                            "type": "function",
                            "function": {
                                "name": "emit_result",
                                "description": "Émet le résultat structuré demandé.",
                                "parameters": schema.model_json_schema(),
                            },
                        }
                    ]
                    payload["tool_choice"] = "auto"  # jamais forcé (refusé par le modèle)
                else:
                    payload["response_format"] = {"type": "json_object"}

                resp = self._http.post("/v1/chat/completions", json=payload)
                resp.raise_for_status()
                data = resp.json()
                usage = data.get("usage") or {}
                tokens_in = usage.get("prompt_tokens", tokens_in)
                tokens_out = usage.get("completion_tokens", tokens_out)
                message = data["choices"][0]["message"]

                raw_json: str | None = None
                tool_calls = message.get("tool_calls") or []
                if tool_calls:
                    raw_json = tool_calls[0]["function"]["arguments"]
                elif message.get("content"):
                    raw_json = _extract_json(message["content"])

                if not raw_json:
                    last_error = "Réponse sans contenu structuré"
                else:
                    try:
                        result = schema.model_validate_json(raw_json)
                        raw_output = result.model_dump(mode="json")
                        self._log(
                            db, function, model, prompt_version, messages,
                            raw_output, None, tokens_in, tokens_out, start,
                        )
                        return result
                    except (ValidationError, json.JSONDecodeError) as e:
                        last_error = f"Sortie non conforme au schéma : {e}"

                # Retry : on renvoie la faute au modèle.
                work_messages = work_messages + [
                    {"role": "assistant", "content": (raw_json or "")[:4000]},
                    {
                        "role": "user",
                        "content": (
                            "Ta réponse précédente n'est pas conforme. "
                            f"Erreur : {last_error[:2000]}\n"
                            "Renvoie UNIQUEMENT l'objet JSON corrigé, conforme au schéma."
                        ),
                    },
                ]
            raise LlmError(f"Échec après {s.llm_max_retries + 1} tentatives : {last_error}")
        except Exception as e:
            self._log(
                db, function, model, prompt_version, messages,
                None, str(e), tokens_in, tokens_out, start,
            )
            raise

    # ── Embeddings ───────────────────────────────────────────────────────

    def embed(self, texts: list[str], *, db: Session | None = None) -> list[list[float]]:
        """Vectorise `texts` via l'alias d'embedding (anti-doublon des propositions).

        Un appel groupé pour tout le lot ; journalisé dans ai_call_log comme les
        autres appels (les textes en entrée, jamais les vecteurs en sortie —
        volumétrie inutile, seule la réussite et le coût comptent).
        """
        s = self.settings
        if not s.litellm_model_embedding:
            raise LlmError("LITELLM_MODEL_EMBEDDING non configuré (alias embedding LiteLLM)")
        start = time.monotonic()
        messages = [{"role": "user", "content": t} for t in texts]
        try:
            resp = self._http.post(
                "/v1/embeddings",
                json={"model": s.litellm_model_embedding, "input": texts},
            )
            resp.raise_for_status()
            data = resp.json()
            usage = data.get("usage") or {}
            vectors = [row["embedding"] for row in sorted(data["data"], key=lambda r: r["index"])]
            if len(vectors) != len(texts):
                raise LlmError(f"Embedding : {len(vectors)} vecteurs pour {len(texts)} textes")
            self._log(
                db, AiFunction.embedding, s.litellm_model_embedding, None, messages,
                {"vectors": len(vectors), "dimension": len(vectors[0]) if vectors else 0},
                None, usage.get("prompt_tokens"), None, start,
            )
            return vectors
        except Exception as e:
            self._log(
                db, AiFunction.embedding, s.litellm_model_embedding, None, messages,
                None, str(e), None, None, start,
            )
            raise

    def _log(
        self,
        db: Session | None,
        function: AiFunction,
        model: str,
        prompt_version: str | None,
        messages: list[dict],
        output: dict | None,
        error: str | None,
        tokens_in: int | None,
        tokens_out: int | None,
        start: float,
    ) -> None:
        if db is None:
            return
        db.add(
            AiCallLog(
                function=function,
                model=model,
                prompt_version=prompt_version,
                input={"messages": _strip_images_for_log(messages)},
                output=output,
                error=error,
                tokens_in=tokens_in,
                tokens_out=tokens_out,
                latency_ms=int((time.monotonic() - start) * 1000),
            )
        )
        db.commit()
