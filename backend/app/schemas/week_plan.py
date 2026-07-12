"""Schéma de sortie IA `WeekPlan` (docs/05) — composition des 7 dîners (F5).

Fabrique dynamique, comme `rating_schema_for` : le schéma embarque le pool
préfiltré par le code et la carte `batch_friendly`, si bien que la validation
Pydantic (le filet du retry) attrape un id hors pool, un jour manquant ou une
stratégie restes incohérente AVANT toute matérialisation.

`dedicated_lunch_recipe_id` n'existe que dans ce schéma d'échange : le code le
matérialise en ligne `planned_meal` à part au jour J+1 (docs/15 §5).
"""

from typing import Literal

from pydantic import BaseModel, Field, model_validator

WEEK_DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")

DayName = Literal["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


class PlannedDinner(BaseModel):
    day: DayName
    recipe_id: int
    dedicated_lunch_recipe_id: int | None = Field(
        default=None,
        description="Recette du tup du midi J+1, UNIQUEMENT si le dîner n'est pas batch_friendly",
    )
    why: str = Field(description="Pourquoi ce plat ce soir-là (1 phrase)")


class WeekPlanProposal(BaseModel):
    dinners: list[PlannedDinner]
    variety_score: float = Field(ge=0, le=1)
    variety_justification: str


def week_plan_schema_for(
    dinner_pool: dict[int, bool],  # id → batch_friendly
    lunch_pool_ids: set[int],
) -> type[WeekPlanProposal]:
    """Schéma contraint au pool du run — les erreurs repartent au modèle (retry)."""

    class ActiveWeekPlanProposal(WeekPlanProposal):
        @model_validator(mode="after")
        def _coherent(self) -> "ActiveWeekPlanProposal":
            days = [d.day for d in self.dinners]
            missing = [d for d in WEEK_DAYS if d not in days]
            dupes = sorted({d for d in days if days.count(d) > 1})
            if missing or dupes:
                raise ValueError(
                    f"7 dîners attendus, un par jour — manquants : {missing or 'aucun'}, "
                    f"en double : {dupes or 'aucun'}"
                )
            used = [d.recipe_id for d in self.dinners]
            repeated = sorted({r for r in used if used.count(r) > 1})
            if repeated:
                raise ValueError(f"Une même recette ne peut pas servir deux dîners : {repeated}")
            for dinner in self.dinners:
                if dinner.recipe_id not in dinner_pool:
                    raise ValueError(
                        f"{dinner.day} : recipe_id {dinner.recipe_id} hors du pool fourni"
                    )
                batch = dinner_pool[dinner.recipe_id]
                lunch = dinner.dedicated_lunch_recipe_id
                if batch and lunch is not None:
                    raise ValueError(
                        f"{dinner.day} : le dîner est batch_friendly (cuisiné en double), "
                        "pas de tup dédié — mets dedicated_lunch_recipe_id à null"
                    )
                if not batch and dinner.day != "sunday" and lunch is None:
                    raise ValueError(
                        f"{dinner.day} : le dîner n'est pas batch_friendly — propose un "
                        "tup dédié pour le midi du lendemain (dedicated_lunch_recipe_id)"
                    )
                if dinner.day == "sunday" and lunch is not None:
                    raise ValueError(
                        "sunday : pas de tup dédié (le lendemain sort de la semaine) — "
                        "préfère un dîner batch_friendly le dimanche"
                    )
                if lunch is not None and lunch not in lunch_pool_ids:
                    raise ValueError(
                        f"{dinner.day} : dedicated_lunch_recipe_id {lunch} hors du pool tup fourni"
                    )
            return self

    return ActiveWeekPlanProposal
