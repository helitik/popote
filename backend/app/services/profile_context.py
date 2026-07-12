"""Contexte profil partagé pour les prompts (docs/01, 16).

Construit, à l'exécution et depuis la base, le bloc de contexte injecté dans les
appels LLM : états (sécurité, à honorer), objectifs santé (orientation),
consignes libres (soft), inventaire disponible et appareils actifs.
Le code reste générique — aucune donnée du foyer en dur.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.db.models import (
    Household,
    HouseholdEquipment,
    HouseholdMember,
    InventoryItem,
    MemberGoal,
    MemberState,
)

_DIET_FR = {
    "omnivore": "omnivore",
    "flexitarian": "flexitarien",
    "vegetarian": "végétarien",
    "vegan": "végan",
    "pescatarian": "pescétarien",
}
_APPETITE_FR = {"small": "petit appétit", "normal": "appétit normal", "large": "gros appétit"}


def member_context(member: HouseholdMember) -> str:
    lines = [f"Membre : {member.name}"]
    diet = _DIET_FR[member.diet.value]
    lines.append(f"- Régime : {diet} · {_APPETITE_FR[member.appetite.value]}")
    if member.states:
        labels = ", ".join(ms.state.label for ms in member.states)
        lines.append(f"- États (SÉCURITÉ, à honorer impérativement) : {labels}")
    if member.goals:
        labels = ", ".join(mg.goal.label for mg in member.goals)
        lines.append(f"- Objectifs santé (à optimiser) : {labels}")
    if member.free_notes:
        lines.append(f"- Consignes libres (préférences, à suivre au mieux) : {member.free_notes}")
    return "\n".join(lines)


def household_context(db: Session, *, include_inventory: bool = True) -> str:
    """Bloc complet : tous les membres + inventaire disponible + appareils actifs."""
    household = db.scalars(select(Household).order_by(Household.id)).first()
    members = db.scalars(
        select(HouseholdMember)
        .options(
            selectinload(HouseholdMember.states).selectinload(MemberState.state),
            selectinload(HouseholdMember.goals).selectinload(MemberGoal.goal),
        )
        .order_by(HouseholdMember.id)
    ).all()
    parts = [f"Foyer : {household.name if household else 'foyer'}"]
    parts.extend(member_context(m) for m in members)

    if include_inventory:
        items = db.scalars(
            select(InventoryItem).where(InventoryItem.available.is_(True)).order_by(InventoryItem.id)
        ).all()
        if items:
            fresh = [i.label for i in items if i.location.value == "fresh"]
            pantry = [i.label for i in items if i.location.value == "pantry"]
            inv = []
            if fresh:
                inv.append(f"frais/potager : {', '.join(fresh)}")
            if pantry:
                inv.append(f"placard/conserves : {', '.join(pantry)}")
            parts.append("Inventaire disponible (anti-gaspi, priorité souple) — " + " ; ".join(inv))

    equipments = db.scalars(
        select(HouseholdEquipment)
        .where(HouseholdEquipment.active.is_(True))
        .options(selectinload(HouseholdEquipment.equipment))
        .order_by(HouseholdEquipment.id)
    ).all()
    if equipments:
        parts.append("Appareils du foyer : " + ", ".join(e.equipment.name for e in equipments))
    return "\n\n".join(parts)
