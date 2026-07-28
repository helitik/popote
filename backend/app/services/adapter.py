"""Résolution d'une adaptation au moment de cuisiner — SANS appel LLM (docs/15 §1-2).

L'écran Adapter lit les adaptations STOCKÉES (générées à l'entrée en bibliothèque)
et les résout selon « qui mange » (choix éphémère, jamais persisté) :
- fusion des substitutions des membres présents + du foyer (union ; en cas de
  conflit sur un même ingrédient, la catégorie `safety` prime) ;
- prorata des portions côté code ;
- étapes modifiées appliquées (conflit : l'adaptation porteuse de substitutions
  `safety` gagne) ;
- un membre présent `not_ok` = refus clair, on ne bricole pas.
"""

from __future__ import annotations

import unicodedata

from pydantic import BaseModel

from app.db.models import Adaptation, AdaptationScope, HouseholdMember, Recipe, Suitability


def _fold(text: str) -> str:
    """minuscules + sans accents, pour apparier substitutions et ingrédients."""
    norm = unicodedata.normalize("NFKD", text.lower().strip())
    return "".join(c for c in norm if not unicodedata.combining(c))


class ResolvedSubstitution(BaseModel):
    from_label: str
    to_label: str
    reason: str
    category: str
    sources: list[str]  # prénoms des membres concernés, ou « foyer »
    ingredient_id: int | None  # recipe_ingredient apparié (None si non retrouvé)


class ResolvedIngredient(BaseModel):
    id: int
    original_label: str
    canonical_name: str
    quantity: float | None  # au prorata des portions
    unit: str
    optional: bool
    group_label: str | None
    substitution: ResolvedSubstitution | None


class ResolvedStep(BaseModel):
    position: int
    instruction: str
    duration_min: int | None
    safety_alert: str | None  # nulle si aucun membre présent ne porte d'état sécurité
    modified: bool
    modified_for: list[str]


class MemberVerdict(BaseModel):
    member_id: int
    name: str
    suitability: str
    justification: str | None


class AdaptResolution(BaseModel):
    recipe_id: int
    title: str
    base_servings: int | None
    servings: int
    factor: float
    ok: bool  # False = refus clair (au moins un présent `not_ok`)
    refusals: list[MemberVerdict]
    member_verdicts: list[MemberVerdict]
    household_suitability: str | None
    substitutions: list[ResolvedSubstitution]
    ingredients: list[ResolvedIngredient]
    steps: list[ResolvedStep]
    warnings: list[str]
    missing_members: list[int]  # présents sans adaptation stockée (pipeline pas passé)
    tips: list[str]  # astuces du foyer — affichées telles quelles en mode cuisine


def _merge_substitutions(
    picked: list[tuple[Adaptation, str]],
) -> list[ResolvedSubstitution]:
    """Union des substitutions ; conflit sur un même `from` → `safety` prime."""
    merged: dict[str, ResolvedSubstitution] = {}
    for adaptation, source in picked:
        for sub in adaptation.substitutions or []:
            key = _fold(str(sub.get("from", "")))
            if not key:
                continue
            candidate = ResolvedSubstitution(
                from_label=sub.get("from", ""),
                to_label=sub.get("to", ""),
                reason=sub.get("reason", ""),
                category=sub.get("category", "taste"),
                sources=[source],
                ingredient_id=None,
            )
            current = merged.get(key)
            if current is None:
                merged[key] = candidate
            elif _fold(current.to_label) == _fold(candidate.to_label):
                if source not in current.sources:
                    current.sources.append(source)
            elif candidate.category == "safety" and current.category != "safety":
                merged[key] = candidate  # la perdante visait un autre `to` : sa
                # source n'est pas reprise (attribution sinon trompeuse)
            # sinon : cibles différentes, la première retenue reste seule créditée
    return list(merged.values())


def _dedupe_by_ingredient(
    substitutions: list[ResolvedSubstitution],
) -> list[ResolvedSubstitution]:
    """Deux libellés `from` différents peuvent viser le même ingrédient (membre vs
    foyer) : on n'en garde qu'une par ligne d'ingrédient, `safety` prime."""
    kept: list[ResolvedSubstitution] = []
    by_ingredient: dict[int, int] = {}  # ingredient_id -> index dans kept
    for sub in substitutions:
        if sub.ingredient_id is None:
            kept.append(sub)
            continue
        index = by_ingredient.get(sub.ingredient_id)
        if index is None:
            by_ingredient[sub.ingredient_id] = len(kept)
            kept.append(sub)
            continue
        current = kept[index]
        winner = sub if sub.category == "safety" and current.category != "safety" else current
        loser = current if winner is sub else sub
        if _fold(winner.to_label) == _fold(loser.to_label):  # même intention :
            for source in loser.sources:  # les sources se cumulent
                if source not in winner.sources:
                    winner.sources.append(source)
        kept[index] = winner
    return kept


def _attach_to_ingredients(
    recipe: Recipe, substitutions: list[ResolvedSubstitution]
) -> None:
    """Apparie chaque substitution à un ingrédient de la recette (texte replié)."""
    for sub in substitutions:
        needle = _fold(sub.from_label)
        for ri in recipe.ingredients:
            hay_label = _fold(ri.original_label)
            hay_canonical = _fold(ri.ingredient.canonical_name)
            if (
                needle in hay_label
                or hay_canonical in needle
                or needle in hay_canonical
            ):
                sub.ingredient_id = ri.id
                break


def resolve_adaptation(
    recipe: Recipe,
    members: list[HouseholdMember],
    present_ids: list[int],
    servings: int,
) -> AdaptResolution:
    """`recipe` chargé avec ingredients/steps/adaptations ; `members` = tout le foyer.

    `present_ids` vide est un choix valide (« personne / aucune adaptation ») :
    aucune adaptation appliquée — ni membre, ni foyer — et la résolution reste
    `ok`, la recette d'origine étant cuisinable telle quelle (portions mises à
    l'échelle, astuces du foyer conservées).
    """
    by_id = {m.id: m for m in members}
    present = [by_id[mid] for mid in present_ids if mid in by_id]
    member_adaptations = {
        a.member_id: a
        for a in recipe.adaptations
        if a.scope == AdaptationScope.member and a.member_id in {m.id for m in present}
    }
    household_adaptation = next(
        (a for a in recipe.adaptations if a.scope == AdaptationScope.household), None
    )

    verdicts = [
        MemberVerdict(
            member_id=m.id,
            name=m.name,
            suitability=member_adaptations[m.id].suitability.value
            if m.id in member_adaptations
            else "unknown",
            justification=member_adaptations[m.id].justification
            if m.id in member_adaptations
            else None,
        )
        for m in present
    ]
    refusals = [v for v in verdicts if v.suitability == Suitability.not_ok.value]
    missing = [m.id for m in present if m.id not in member_adaptations]

    # Adaptations effectivement appliquées : membres présents non-refusés + foyer.
    picked: list[tuple[Adaptation, str]] = [
        (member_adaptations[m.id], m.name)
        for m in present
        if m.id in member_adaptations
        and member_adaptations[m.id].suitability != Suitability.not_ok
    ]
    # L'adaptation « foyer » est un compromis construit à partir des profils :
    # personne de coché = aucune adaptation, elle ne s'applique donc pas non plus.
    if household_adaptation is not None and present:
        picked.append((household_adaptation, "foyer"))

    substitutions = _merge_substitutions(picked)
    _attach_to_ingredients(recipe, substitutions)
    substitutions = _dedupe_by_ingredient(substitutions)
    subs_by_ingredient = {s.ingredient_id: s for s in substitutions if s.ingredient_id}

    factor = (servings / recipe.base_servings) if recipe.base_servings else 1.0
    ingredients = [
        ResolvedIngredient(
            id=ri.id,
            original_label=ri.original_label,
            canonical_name=ri.ingredient.canonical_name,
            quantity=round(float(ri.quantity) * factor, 2)
            if ri.quantity is not None
            else None,
            unit=ri.unit.value,
            optional=ri.optional,
            group_label=ri.group_label,
            substitution=subs_by_ingredient.get(ri.id),
        )
        for ri in recipe.ingredients
    ]

    # Étapes modifiées : conflit sur une même position → l'adaptation qui porte
    # des substitutions `safety` gagne.
    def has_safety(a: Adaptation) -> bool:
        return any(s.get("category") == "safety" for s in (a.substitutions or []))

    step_overrides: dict[int, tuple[str, list[str], bool]] = {}
    for adaptation, source in picked:
        for mod in adaptation.modified_steps or []:
            position = int(mod.get("position", 0))
            instruction = str(mod.get("instruction", "")).strip()
            if not position or not instruction:
                continue
            current = step_overrides.get(position)
            if current is None:
                step_overrides[position] = (instruction, [source], has_safety(adaptation))
            elif _fold(current[0]) == _fold(instruction):
                current[1].append(source)
            elif has_safety(adaptation) and not current[2]:
                step_overrides[position] = (instruction, [source], True)

    show_alerts = any(m.states for m in present)
    steps = []
    for s in recipe.steps:
        override = step_overrides.get(s.position)
        steps.append(
            ResolvedStep(
                position=s.position,
                instruction=override[0] if override else s.instruction,
                duration_min=s.duration_min,
                safety_alert=s.safety_alert if show_alerts else None,
                modified=override is not None,
                modified_for=override[1] if override else [],
            )
        )

    warnings: list[str] = []
    for adaptation, _source in picked:
        for w in adaptation.warnings or []:
            if w not in warnings:
                warnings.append(w)

    return AdaptResolution(
        recipe_id=recipe.id,
        title=recipe.title,
        base_servings=recipe.base_servings,
        servings=servings,
        factor=round(factor, 4),
        ok=not refusals,
        refusals=refusals,
        member_verdicts=verdicts,
        household_suitability=household_adaptation.suitability.value
        if household_adaptation
        else None,
        substitutions=substitutions,
        ingredients=ingredients,
        steps=steps,
        warnings=warnings,
        missing_members=missing,
        tips=[t.content for t in recipe.tips],
    )
