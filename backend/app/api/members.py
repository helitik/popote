"""Membres du foyer : CRUD complet + nomenclatures (états, objectifs santé).

Règle de cohérence (docs/01, maquette) : « Toxo non-immunisée » est un sous-état
révélé sous Grossesse — décocher Grossesse retire aussi la toxo.

Changement de profil (états/objectifs cochés, membre ajouté/retiré) → job de
régénération batch de la bibliothèque (docs/15 §4). Régime/appétit/consignes
libres ne déclenchent PAS (la textarea sauvegarde en continu — ce serait un job
de 200+ appels LLM par frappe) ; ils seront pris au prochain re-jugement.
"""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session, selectinload

from app.api.household import current_household
from app.db.base import get_db
from app.db.models import (
    Adaptation,
    Appetite,
    Diet,
    Equipment,
    HealthGoal,
    HouseholdMember,
    MemberGoal,
    MemberState,
    RatingCriterion,
    State,
)
from app.services.pipeline import enqueue_library_regen

router = APIRouter(tags=["members"])

TOXO_KEY = "toxo_non_immunisee"
PREGNANCY_KEY = "grossesse"


# ── Nomenclatures ────────────────────────────────────────────────────────────


class NomenclatureItem(BaseModel):
    id: int
    key: str
    label: str

    model_config = {"from_attributes": True}


class EquipmentItem(BaseModel):
    id: int
    name: str
    type: str


class CriterionItem(BaseModel):
    id: int
    key: str
    label: str
    type: str
    scale: str
    domain: str
    active: bool


@router.get("/nomenclatures")
def nomenclatures(db: Session = Depends(get_db)) -> dict:
    states = db.scalars(select(State).order_by(State.id)).all()
    goals = db.scalars(select(HealthGoal).order_by(HealthGoal.id)).all()
    equipment = db.scalars(select(Equipment).order_by(Equipment.id)).all()
    criteria = db.scalars(select(RatingCriterion).order_by(RatingCriterion.id)).all()
    return {
        "states": [NomenclatureItem.model_validate(s) for s in states],
        "health_goals": [NomenclatureItem.model_validate(g) for g in goals],
        "equipment_catalog": [
            EquipmentItem(id=e.id, name=e.name, type=e.type.value) for e in equipment
        ],
        "rating_criteria": [
            CriterionItem(
                id=c.id, key=c.key, label=c.label, type=c.type.value,
                scale=c.scale, domain=c.domain.value, active=c.active,
            )
            for c in criteria
        ],
    }


# ── Membres ──────────────────────────────────────────────────────────────────


class MemberOut(BaseModel):
    id: int
    name: str
    diet: Diet
    appetite: Appetite
    free_notes: str | None
    state_ids: list[int]
    goal_ids: list[int]


class MemberIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    diet: Diet = Diet.omnivore
    appetite: Appetite = Appetite.normal
    free_notes: str | None = None
    state_ids: list[int] = Field(default_factory=list)
    goal_ids: list[int] = Field(default_factory=list)


def _member_out(m: HouseholdMember) -> MemberOut:
    return MemberOut(
        id=m.id,
        name=m.name,
        diet=m.diet,
        appetite=m.appetite,
        free_notes=m.free_notes,
        state_ids=[ms.state_id for ms in m.states],
        goal_ids=[mg.goal_id for mg in m.goals],
    )


def _load_member(db: Session, member_id: int) -> HouseholdMember:
    member = db.scalars(
        select(HouseholdMember)
        .where(HouseholdMember.id == member_id)
        .options(
            selectinload(HouseholdMember.states).selectinload(MemberState.state),
            selectinload(HouseholdMember.goals),
        )
    ).first()
    if member is None:
        raise HTTPException(404, "Membre introuvable")
    return member


def _apply_state_coherence(db: Session, state_ids: list[int]) -> list[int]:
    """La toxo non-immunisée n'existe que sous grossesse (état révélé)."""
    states = {s.id: s.key for s in db.scalars(select(State).where(State.id.in_(state_ids)))}
    unknown = set(state_ids) - set(states)
    if unknown:
        raise HTTPException(422, f"États inconnus : {sorted(unknown)}")
    keys = set(states.values())
    if TOXO_KEY in keys and PREGNANCY_KEY not in keys:
        state_ids = [sid for sid in state_ids if states[sid] != TOXO_KEY]
    return state_ids


def _set_links(db: Session, member: HouseholdMember, state_ids: list[int], goal_ids: list[int]):
    goals = db.scalars(select(HealthGoal).where(HealthGoal.id.in_(goal_ids))).all()
    if len(goals) != len(set(goal_ids)):
        raise HTTPException(422, "Objectifs santé inconnus")
    member.states = [MemberState(state_id=sid) for sid in dict.fromkeys(state_ids)]
    member.goals = [MemberGoal(goal_id=gid) for gid in dict.fromkeys(goal_ids)]


@router.get("/members", response_model=list[MemberOut])
def list_members(db: Session = Depends(get_db)):
    household = current_household(db)
    members = db.scalars(
        select(HouseholdMember)
        .where(HouseholdMember.household_id == household.id)
        .options(selectinload(HouseholdMember.states), selectinload(HouseholdMember.goals))
        .order_by(HouseholdMember.id)
    ).all()
    return [_member_out(m) for m in members]


@router.post("/members", response_model=MemberOut, status_code=201)
def create_member(payload: MemberIn, db: Session = Depends(get_db)):
    household = current_household(db)
    state_ids = _apply_state_coherence(db, payload.state_ids)
    member = HouseholdMember(
        household_id=household.id,
        name=payload.name,
        diet=payload.diet,
        appetite=payload.appetite,
        free_notes=payload.free_notes,
    )
    _set_links(db, member, state_ids, payload.goal_ids)
    db.add(member)
    db.flush()
    db.commit()  # le job lit dans une autre session
    enqueue_library_regen(f"Nouveau membre « {member.name} » — jugement de la bibliothèque")
    return _member_out(member)


@router.put("/members/{member_id}", response_model=MemberOut)
def update_member(member_id: int, payload: MemberIn, db: Session = Depends(get_db)):
    member = _load_member(db, member_id)
    state_ids = _apply_state_coherence(db, payload.state_ids)
    old_states = {ms.state_id for ms in member.states}
    old_goals = {mg.goal_id for mg in member.goals}
    member.name = payload.name
    member.diet = payload.diet
    member.appetite = payload.appetite
    member.free_notes = payload.free_notes
    _set_links(db, member, state_ids, payload.goal_ids)
    db.flush()
    if old_states != set(state_ids) or old_goals != set(payload.goal_ids):
        db.commit()  # le job lit dans une autre session
        enqueue_library_regen(
            f"Profil de « {member.name} » modifié — re-jugement de la bibliothèque"
        )
    return _member_out(member)


@router.delete("/members/{member_id}", status_code=204)
def delete_member(member_id: int, db: Session = Depends(get_db)):
    member = _load_member(db, member_id)
    db.execute(delete(Adaptation).where(Adaptation.member_id == member.id))
    name = member.name
    db.delete(member)
    db.commit()
    enqueue_library_regen(f"Membre « {name} » retiré — re-jugement de la bibliothèque")
