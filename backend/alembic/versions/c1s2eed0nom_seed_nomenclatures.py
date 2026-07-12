"""Seed des nomenclatures (docs/01, 10) + foyer initial.

- `state`, `health_goal` : groupes cochables de l'écran Profils.
- `rating_criterion` : catalogue v1 (docs/10) — tout estimé par le LLM (value + justification).
- `equipment` : parc d'appareils courant (extensible depuis l'écran Profils).
- `household` : une ligne générique (mono-tenant) — les membres et profils se
  saisissent via l'app, jamais en migration (dépôt public).

Revision ID: c1s2eed0nom
Revises: b4aba55c257e
"""

import sqlalchemy as sa

from alembic import op

revision = "c1s2eed0nom"
down_revision = "b4aba55c257e"
branch_labels = None
depends_on = None

STATES = [
    ("grossesse", "🤰 Grossesse"),
    ("toxo_non_immunisee", "🧫 Toxo non-immunisée"),
    ("allaitement", "🍼 Allaitement"),
]

HEALTH_GOALS = [
    ("perte_graisse", "📉 Perte de graisse"),
    ("reduc_sucre", "🍬 Moins de sucre"),
    ("reduc_sel", "🧂 Moins de sel"),
    ("reduc_graisses_saturees", "🧈 Moins de graisses saturées"),
    ("omega3", "🐟 Plus d’oméga-3"),
    ("portions_maitrisees", "🍽 Portions maîtrisées"),
    ("fibres", "🌾 Plus de fibres"),
]

# (key, label, type, scale, domain)
RATING_CRITERIA = [
    ("graisses_saturees", "Graisses saturées (AGS)", "score", "A-E", "nutrition"),
    ("sucres_ig", "Sucres ajoutés & charge glycémique", "score", "A-E", "nutrition"),
    ("omega3", "Richesse en oméga-3", "score", "A-E", "nutrition"),
    ("bilan_lipidique", "Bilan lipidique (synthèse)", "score", "A-E", "nutrition"),
    ("sel", "Teneur en sel (sodium)", "score", "A-E", "nutrition"),
    ("densite_calorique", "Densité calorique / portion", "score", "A-E", "nutrition"),
    ("apports_grossesse", "Apports clés grossesse", "score", "A-E", "nutrition"),
    ("equilibre", "Équilibre nutritionnel global", "score", "A-E", "nutrition"),
    ("part_vegetale", "Part végétale / légumes & légumineuses", "score", "A-E", "nutrition"),
    ("temps", "Rapidité de préparation", "score", "minutes", "practical"),
    ("difficulte", "Difficulté", "score", "1-5", "practical"),
    ("cout", "Coût par portion", "score", "€-€€€", "cost"),
]

EQUIPMENT = [
    ("Four", "oven"),
    ("Monsieur Cuisine", "food_processor"),
    ("Multi Délices", "yogurt_maker"),
    ("Autocuiseur", "other"),
    ("Wok", "stovetop"),
    ("Friteuse à air", "other"),
    ("Robot pâtissier", "other"),
]


def upgrade() -> None:
    conn = op.get_bind()
    for key, label in STATES:
        conn.execute(
            sa.text("INSERT INTO state (key, label) VALUES (:k, :l)"), {"k": key, "l": label}
        )
    for key, label in HEALTH_GOALS:
        conn.execute(
            sa.text("INSERT INTO health_goal (key, label) VALUES (:k, :l)"),
            {"k": key, "l": label},
        )
    for key, label, ctype, scale, domain in RATING_CRITERIA:
        conn.execute(
            sa.text(
                "INSERT INTO rating_criterion (key, label, type, scale, domain, active) "
                "VALUES (:k, :l, :t, :s, :d, true)"
            ),
            {"k": key, "l": label, "t": ctype, "s": scale, "d": domain},
        )
    for name, etype in EQUIPMENT:
        conn.execute(
            sa.text("INSERT INTO equipment (name, type) VALUES (:n, :t)"),
            {"n": name, "t": etype},
        )
    conn.execute(
        sa.text("INSERT INTO household (name, created_at) VALUES ('Mon foyer', now())")
    )


def downgrade() -> None:
    conn = op.get_bind()
    conn.execute(sa.text("DELETE FROM household WHERE name = 'Mon foyer'"))
    conn.execute(sa.text("DELETE FROM equipment"))
    conn.execute(sa.text("DELETE FROM rating_criterion"))
    conn.execute(sa.text("DELETE FROM health_goal"))
    conn.execute(sa.text("DELETE FROM state"))
