"""Seed offline — étape 2 : insertion des JSON relus en base (rejouable).

Pour chaque dossier de seed/out/ (un par PDF) :
  - `source_scan` retrouvé/créé par empreinte SHA-256 du PDF ;
  - rejouable : les recettes déjà liées à ce scan sont supprimées puis
    réinsérées depuis les JSON (l'état relu fait foi) ;
  - un JSON supprimé ou marqué `"_skip": true` n'est pas inséré ;
  - recettes en `origin=paper`, `status=approved` (patrimoine validé à la relecture) ;
  - ingrédients normalisés dans le dictionnaire `ingredient` (find-or-create),
    idem appareils et tags.

Le lien Drive d'audit peut être fourni via seed/out/drive_map.json :
    { "plat.pdf": {"drive_file_id": "...", "drive_url": "https://..."} }
(sinon : nom de fichier en guise d'identifiant, URL vide).

Usage (depuis la racine du repo, DATABASE_URL pointant la base cible) :
    uv run --project backend --env-file .env python scripts/seed/insert.py
"""

import argparse
import datetime as dt
import hashlib
import json
import re
from pathlib import Path

from common import REPO_ROOT  # noqa: I001 — bootstrap sys.path avant les imports app

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.base import SessionLocal
from app.db.models import (
    DishType,
    Difficulty,
    Equipment,
    EquipmentType,
    Ingredient,
    Recipe,
    RecipeEquipment,
    RecipeIngredient,
    RecipeOrigin,
    RecipeStatus,
    RecipeStep,
    RecipeTag,
    SourceScan,
    Tag,
    Unit,
)
from app.schemas.extraction import SeedRecipeExtraction


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def page_count(pdf: Path) -> int:
    import subprocess

    out = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True, check=True)
    for line in out.stdout.splitlines():
        if line.startswith("Pages:"):
            return int(line.split()[-1])
    return 0


def find_or_create_ingredient(db: Session, canonical_name: str, cache: dict) -> Ingredient:
    key = canonical_name.strip().lower()
    if key in cache:
        return cache[key]
    ing = db.scalars(select(Ingredient).where(Ingredient.canonical_name == key)).first()
    if ing is None:
        ing = Ingredient(canonical_name=key)
        db.add(ing)
        db.flush()
    cache[key] = ing
    return ing


# Ustensiles/contenants courants que le modèle glisse parfois malgré la consigne :
# ils ne sont ni des appareils du foyer ni des filtres de bibliothèque pertinents.
_UTENSIL_PATTERNS = re.compile(
    r"^(casserole|poele|poêle|sauteuse|saladier|fouet|spatule|couteau|planche|passoire"
    r"|bol|verre|cuillere|cuillère|louche|rouleau|refrigerateur|réfrigérateur|frigo"
    r"|congelateur|congélateur|cocotte|marmite|faitout"
    r"|moule.*|plat .*|ramequin.*|terrine|pot.*|bocaux?|balance)$",
    re.IGNORECASE,
)


def is_utensil(name: str) -> bool:
    return bool(_UTENSIL_PATTERNS.match(name.strip()))


# Les livres nomment parfois l'appareil générique ou concurrent ; le parc du
# foyer fait foi (Thermomix → Monsieur Cuisine, la yaourtière = Multi Délices).
_EQUIPMENT_ALIASES = {
    "thermomix": "Monsieur Cuisine",
    "yaourtiere": "Multi Délices",
    "yaourtière": "Multi Délices",
    "robot cuiseur": "Monsieur Cuisine",
}


def canonical_equipment(name: str) -> str:
    return _EQUIPMENT_ALIASES.get(name.strip().lower(), name.strip())


def find_or_create_equipment(db: Session, name: str, cache: dict) -> Equipment:
    key = name.strip()
    if key.lower() in cache:
        return cache[key.lower()]
    eq = db.scalars(select(Equipment).where(Equipment.name.ilike(key))).first()
    if eq is None:
        eq = Equipment(name=key, type=EquipmentType.other)
        db.add(eq)
        db.flush()
    cache[key.lower()] = eq
    return eq


def find_or_create_tag(db: Session, label: str, cache: dict) -> Tag:
    key = label.strip().lower()
    if key in cache:
        return cache[key]
    tag = db.scalars(select(Tag).where(Tag.label == key)).first()
    if tag is None:
        tag = Tag(label=key)
        db.add(tag)
        db.flush()
    cache[key] = tag
    return tag


def insert_pdf_dir(db: Session, pdf_dir: Path, drive_map: dict, approved_by: str | None) -> int:
    index = json.loads((pdf_dir / "_index.json").read_text(encoding="utf-8"))
    pdf_path = REPO_ROOT / index["pdf_path"]
    if not pdf_path.exists():
        print(f"  ⚠ PDF source absent ({pdf_path}) — dossier ignoré")
        return 0

    digest = sha256(pdf_path)
    scan = db.scalars(select(SourceScan).where(SourceScan.hash == digest)).first()
    drive = drive_map.get(index["pdf"], {})
    if scan is None:
        scan = SourceScan(
            drive_file_id=drive.get("drive_file_id", index["pdf"]),
            drive_url=drive.get("drive_url", ""),
            page_count=page_count(pdf_path),
            hash=digest,
        )
        db.add(scan)
        db.flush()
    else:
        # Rejouable : l'état relu des JSON remplace l'insertion précédente.
        for old in db.scalars(select(Recipe).where(Recipe.source_scan_id == scan.id)):
            db.delete(old)
        db.flush()

    caches: dict[str, dict] = {"ing": {}, "eq": {}, "tag": {}}
    count = 0
    for path in sorted(pdf_dir.glob("[0-9]*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("_skip"):
            print(f"  – {path.name} : _skip")
            continue
        payload = {k: v for k, v in data.items() if not k.startswith("_")}
        extraction = SeedRecipeExtraction.model_validate(payload)

        recipe = Recipe(
            title=extraction.title,
            description=extraction.description,
            dish_type=DishType(extraction.dish_type),
            base_servings=extraction.base_servings,
            prep_time_min=extraction.prep_time_min,
            cook_time_min=extraction.cook_time_min,
            difficulty=Difficulty(extraction.difficulty) if extraction.difficulty else None,
            origin=RecipeOrigin.paper,
            status=RecipeStatus.approved,
            batch_friendly=extraction.batch_friendly,
            source_scan_id=scan.id,
            page_start=extraction.page_start,
            page_end=extraction.page_end,
            approved_at=dt.datetime.now(dt.UTC),
            approved_by=approved_by,
        )
        recipe.ingredients = [
            RecipeIngredient(
                ingredient_id=find_or_create_ingredient(db, i.canonical_name, caches["ing"]).id,
                original_label=i.original_label[:240],
                quantity=i.quantity,
                unit=Unit(i.unit),
                optional=i.optional,
                group_label=i.group_label,
            )
            for i in extraction.ingredients
        ]
        recipe.steps = [
            RecipeStep(
                position=s.position,
                instruction=s.instruction,
                duration_min=s.duration_min,
                technique=s.technique,
                safety_alert=s.safety_alert,
            )
            for s in extraction.steps
        ]
        equipment_names = dict.fromkeys(
            canonical_equipment(e) for e in extraction.equipments if not is_utensil(e)
        )
        recipe.equipments = [
            RecipeEquipment(equipment_id=find_or_create_equipment(db, e, caches["eq"]).id)
            for e in equipment_names
        ]
        recipe.tags = [
            RecipeTag(tag_id=find_or_create_tag(db, t, caches["tag"]).id)
            for t in dict.fromkeys(extraction.tags)
        ]
        db.add(recipe)
        count += 1
        print(f"  ✓ {path.name} → « {extraction.title} » (p{extraction.page_start}-{extraction.page_end})")
    return count


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dir", default=str(REPO_ROOT / "seed" / "out"))
    parser.add_argument(
        "--approved-by", default=None, help="Prénom du relecteur (optionnel, docs/15 §9)"
    )
    args = parser.parse_args()
    out_root = Path(args.dir)

    drive_map_path = out_root / "drive_map.json"
    drive_map = (
        json.loads(drive_map_path.read_text(encoding="utf-8")) if drive_map_path.exists() else {}
    )

    db = SessionLocal()
    total = 0
    try:
        for pdf_dir in sorted(p for p in out_root.iterdir() if (p / "_index.json").exists()):
            print(f"→ {pdf_dir.name}")
            total += insert_pdf_dir(db, pdf_dir, drive_map, args.approved_by)
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
    print(f"\n{total} recette(s) insérées (origin=paper, approved).")


if __name__ == "__main__":
    main()
