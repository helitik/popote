"""Rattache le parc d'appareils seedé au foyer (household_equipment, actifs).

Les 7 appareils du catalogue (migration c1s2eed0nom) sont ceux du foyer :
l'écran Profils doit les afficher d'emblée, le toggle `active` et l'ajout
libre restant disponibles. Aucune donnée sensible (noms d'appareils grand
public).

Revision ID: d2equ1pfoyer
Revises: c1s2eed0nom
"""

import sqlalchemy as sa

from alembic import op

revision = "d2equ1pfoyer"
down_revision = "c1s2eed0nom"
branch_labels = None
depends_on = None

# Mêmes noms que la migration c1s2eed0nom (parc du foyer).
EQUIPMENT_NAMES = [
    "Four",
    "Monsieur Cuisine",
    "Multi Délices",
    "Autocuiseur",
    "Wok",
    "Friteuse à air",
    "Robot pâtissier",
]


def upgrade() -> None:
    conn = op.get_bind()
    conn.execute(
        sa.text(
            "INSERT INTO household_equipment (household_id, equipment_id, active) "
            "SELECT h.id, e.id, true FROM household h, equipment e "
            "WHERE e.name = ANY(:names) "
            "AND NOT EXISTS (SELECT 1 FROM household_equipment he "
            "  WHERE he.household_id = h.id AND he.equipment_id = e.id)"
        ),
        {"names": EQUIPMENT_NAMES},
    )


def downgrade() -> None:
    conn = op.get_bind()
    conn.execute(
        sa.text(
            "DELETE FROM household_equipment he USING equipment e "
            "WHERE he.equipment_id = e.id AND e.name = ANY(:names)"
        ),
        {"names": EQUIPMENT_NAMES},
    )
