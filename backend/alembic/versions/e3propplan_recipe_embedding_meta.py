"""Session 3 — colonnes recette pour le cron de propositions.

- `recipe.embedding` (pgvector, dimension libre) : anti-doublon des candidates
  IA par similarité — dimension non figée car le modèle d'embedding est un
  alias LiteLLM interchangeable ; pas d'index (scan exact, échelle foyer).
- `recipe.proposal_meta` (jsonb) : « pourquoi » / « à qui ça convient » /
  réserves d'une candidate IA, affichés dans l'onglet Idées.
- valeur `embedding` ajoutée à l'enum `ai_call_log_function` (journalisation
  des appels d'embedding comme les autres appels LLM).

Revision ID: e3propplan
Revises: d2equ1pfoyer
"""

import sqlalchemy as sa
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "e3propplan"
down_revision = "d2equ1pfoyer"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("recipe", sa.Column("embedding", Vector(), nullable=True))
    op.add_column("recipe", sa.Column("proposal_meta", JSONB(), nullable=True))
    op.execute("ALTER TYPE ai_call_log_function ADD VALUE IF NOT EXISTS 'embedding'")


def downgrade() -> None:
    op.drop_column("recipe", "proposal_meta")
    op.drop_column("recipe", "embedding")
    # La valeur d'enum ajoutée est conservée (retrait non supporté par PostgreSQL).
