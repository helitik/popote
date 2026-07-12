"""Embeddings de recettes — le socle de l'anti-doublon des propositions (F4).

Le vecteur d'une recette encode « ce que c'est comme plat » : titre + ingrédients
canoniques. Les étapes n'y entrent pas (deux gratins de courgettes restent le même
plat quelle que soit la rédaction), les quantités non plus.

Self-healing : `ensure_recipe_embeddings` vectorise tout ce qui manque (nouvelles
recettes, backfill initial, changement de titre non couvert). Le cron propositions
l'appelle en préambule — aucun backfill séparé à orchestrer. Les recettes
`rejected` sont vectorisées aussi : une candidate trop proche d'une recette
refusée ne doit jamais revenir.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.db.models import Recipe, RecipeIngredient
from app.llm.client import LlmClient

# Taille des lots envoyés à l'endpoint /embeddings (payload raisonnable).
BATCH_SIZE = 16


def recipe_embedding_text(recipe: Recipe) -> str:
    ingredients = ", ".join(
        ri.ingredient.canonical_name for ri in recipe.ingredients if ri.ingredient
    )
    return f"{recipe.title}\nIngrédients : {ingredients}" if ingredients else recipe.title


def proposal_embedding_text(title: str, ingredient_names: list[str]) -> str:
    """Même forme que `recipe_embedding_text`, pour une candidate pas encore en base."""
    ingredients = ", ".join(n for n in ingredient_names if n)
    return f"{title}\nIngrédients : {ingredients}" if ingredients else title


def ensure_recipe_embeddings(db: Session, client: LlmClient) -> int:
    """Vectorise toutes les recettes sans embedding. Retourne le nombre traité."""
    recipes = (
        db.execute(
            select(Recipe)
            .where(Recipe.embedding.is_(None))
            .options(selectinload(Recipe.ingredients).selectinload(RecipeIngredient.ingredient))
            .order_by(Recipe.id)
        )
        .scalars()
        .all()
    )
    for start in range(0, len(recipes), BATCH_SIZE):
        batch = recipes[start : start + BATCH_SIZE]
        vectors = client.embed([recipe_embedding_text(r) for r in batch], db=db)
        for recipe, vector in zip(batch, vectors, strict=True):
            recipe.embedding = vector
        db.commit()
    return len(recipes)
