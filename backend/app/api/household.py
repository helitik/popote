"""Foyer : identité, inventaire (2 listes + toggle available), équipement (toggle actif)."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.db.base import get_db
from app.db.models import (
    Equipment,
    EquipmentType,
    Household,
    HouseholdEquipment,
    InventoryItem,
    InventoryLocation,
)

router = APIRouter(tags=["household"])


def current_household(db: Session) -> Household:
    """Mono-tenant : le foyer est l'unique ligne `household` (seedée en migration)."""
    household = db.scalars(select(Household).order_by(Household.id)).first()
    if household is None:
        raise HTTPException(500, "Aucun foyer en base — migrations non appliquées ?")
    return household


# ── Foyer ────────────────────────────────────────────────────────────────────


class HouseholdOut(BaseModel):
    id: int
    name: str
    target_budget: float | None

    model_config = {"from_attributes": True}


class HouseholdIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    target_budget: float | None = None


@router.get("/household", response_model=HouseholdOut)
def get_household(db: Session = Depends(get_db)):
    return current_household(db)


@router.put("/household", response_model=HouseholdOut)
def update_household(payload: HouseholdIn, db: Session = Depends(get_db)):
    household = current_household(db)
    household.name = payload.name
    household.target_budget = payload.target_budget
    return household


# ── Inventaire ───────────────────────────────────────────────────────────────


class InventoryItemOut(BaseModel):
    id: int
    label: str
    location: InventoryLocation
    available: bool

    model_config = {"from_attributes": True}


class InventoryItemIn(BaseModel):
    label: str = Field(min_length=1, max_length=120)
    location: InventoryLocation = InventoryLocation.fresh


class InventoryItemPatch(BaseModel):
    label: str | None = Field(default=None, min_length=1, max_length=120)
    available: bool | None = None


@router.get("/household/inventory", response_model=list[InventoryItemOut])
def list_inventory(db: Session = Depends(get_db)):
    household = current_household(db)
    return db.scalars(
        select(InventoryItem)
        .where(InventoryItem.household_id == household.id)
        .order_by(InventoryItem.id)
    ).all()


@router.post("/household/inventory", response_model=InventoryItemOut, status_code=201)
def add_inventory(payload: InventoryItemIn, db: Session = Depends(get_db)):
    household = current_household(db)
    item = InventoryItem(household_id=household.id, label=payload.label, location=payload.location)
    db.add(item)
    db.flush()
    return item


@router.patch("/household/inventory/{item_id}", response_model=InventoryItemOut)
def patch_inventory(item_id: int, payload: InventoryItemPatch, db: Session = Depends(get_db)):
    item = db.get(InventoryItem, item_id)
    if item is None:
        raise HTTPException(404, "Aliment introuvable")
    if payload.label is not None:
        item.label = payload.label
    if payload.available is not None:
        item.available = payload.available
    return item


@router.delete("/household/inventory/{item_id}", status_code=204)
def delete_inventory(item_id: int, db: Session = Depends(get_db)):
    item = db.get(InventoryItem, item_id)
    if item is None:
        raise HTTPException(404, "Aliment introuvable")
    db.delete(item)


# ── Équipement du foyer ──────────────────────────────────────────────────────


class HouseholdEquipmentOut(BaseModel):
    id: int
    equipment_id: int
    name: str
    type: EquipmentType
    active: bool


class HouseholdEquipmentIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    type: EquipmentType = EquipmentType.other


def _he_out(he: HouseholdEquipment) -> HouseholdEquipmentOut:
    return HouseholdEquipmentOut(
        id=he.id,
        equipment_id=he.equipment_id,
        name=he.equipment.name,
        type=he.equipment.type,
        active=he.active,
    )


@router.get("/household/equipment", response_model=list[HouseholdEquipmentOut])
def list_household_equipment(db: Session = Depends(get_db)):
    household = current_household(db)
    rows = db.scalars(
        select(HouseholdEquipment)
        .where(HouseholdEquipment.household_id == household.id)
        .options(selectinload(HouseholdEquipment.equipment))
        .order_by(HouseholdEquipment.id)
    ).all()
    return [_he_out(he) for he in rows]


@router.post("/household/equipment", response_model=HouseholdEquipmentOut, status_code=201)
def add_household_equipment(payload: HouseholdEquipmentIn, db: Session = Depends(get_db)):
    household = current_household(db)
    equipment = db.scalars(select(Equipment).where(Equipment.name == payload.name)).first()
    if equipment is None:
        equipment = Equipment(name=payload.name, type=payload.type)
        db.add(equipment)
        db.flush()
    existing = db.scalars(
        select(HouseholdEquipment).where(
            HouseholdEquipment.household_id == household.id,
            HouseholdEquipment.equipment_id == equipment.id,
        )
    ).first()
    if existing is not None:
        return _he_out(existing)
    he = HouseholdEquipment(household_id=household.id, equipment_id=equipment.id, active=True)
    db.add(he)
    db.flush()
    return _he_out(he)


class HouseholdEquipmentPatch(BaseModel):
    active: bool


@router.patch("/household/equipment/{he_id}", response_model=HouseholdEquipmentOut)
def patch_household_equipment(
    he_id: int, payload: HouseholdEquipmentPatch, db: Session = Depends(get_db)
):
    he = db.get(HouseholdEquipment, he_id)
    if he is None:
        raise HTTPException(404, "Appareil introuvable")
    he.active = payload.active
    return _he_out(he)


@router.delete("/household/equipment/{he_id}", status_code=204)
def delete_household_equipment(he_id: int, db: Session = Depends(get_db)):
    he = db.get(HouseholdEquipment, he_id)
    if he is None:
        raise HTTPException(404, "Appareil introuvable")
    db.delete(he)
