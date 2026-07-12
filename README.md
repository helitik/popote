# 🍲 Popote

Livre de recettes familial supervisé par IA, auto-hébergé.

Popote ne se contente pas de filtrer un catalogue : il **adapte chaque recette au
profil réel du foyer** — états physiologiques (ex. grossesse), objectifs santé,
goûts, inventaire du potager — et planifie des semaines variées à partir des
recettes approuvées.

## Principes

- **Le LLM juge, l'humain décide.** L'IA évalue chaque recette par profil et
  propose des adaptations justifiées (substitutions, cuisson) ; le foyer relit
  et choisit avant de cuisiner. Pas de blocage automatique — le garde-fou est
  humain.
- **Sorties structurées.** Tous les appels LLM passent par des schémas JSON
  validés (Pydantic), jamais de texte libre à reparser.
- **Les recettes sont des données.** Stockage structuré en PostgreSQL
  (ingrédients normalisés, étapes, notations A–E justifiées) ; les photos sont
  un média séparé.
- **Souverain.** Conçu pour tourner en auto-hébergé derrière un proxy interne,
  avec un proxy LiteLLM pour l'abstraction des modèles.

## Stack

| Couche | Choix |
|---|---|
| Frontend | React + TypeScript, PWA (Vite) |
| Backend | Python, FastAPI, Pydantic |
| Base de données | PostgreSQL + pgvector |
| IA | LiteLLM (OpenAI-compatible), structured output / tool use |
| Déploiement | Docker Compose |

## Structure

```
backend/        API FastAPI + SQLAlchemy/Alembic (25 tables) + client LiteLLM
frontend/       PWA React TS (Vite), design system « Popote »
scripts/seed/   seed offline : PDF scannés → vision LLM → JSON relus → insert
deploy/         exemple de vhost reverse-proxy (placeholders)
```

## Développement

Prérequis : [uv](https://docs.astral.sh/uv/), Node ≥ 20, Docker.

```bash
# Base locale (pgvector) + migrations
docker run -d --name cookbook-pg -e POSTGRES_USER=cookbook -e POSTGRES_PASSWORD=cookbook \
  -e POSTGRES_DB=cookbook -p 5433:5432 pgvector/pgvector:pg16
cd backend && uv sync && uv run alembic upgrade head

# API (http://localhost:8000/api/docs)
uv run uvicorn app.main:app --reload --port 8000

# Front (http://localhost:5173, proxy /api → :8000)
cd frontend && npm install && npm run dev

# Qualité
cd backend && uv run ruff check . && uv run mypy app && uv run pytest
cd frontend && npm run typecheck && npm run build
```

Variables d'environnement : voir `.env.example` (le `.env` n'est jamais versionné).

Test LLM de bout en bout (journalisé dans `ai_call_log`) :

```bash
uv run --env-file ../.env python -m app.cli llm-test            # alias texte
uv run --env-file ../.env python -m app.cli llm-test --image p.png  # alias vision
```

## Seed offline (amorçage de la bibliothèque)

Les scans (privés, non versionnés) sont traités hors application :

```bash
uv run --project backend --env-file .env python scripts/seed/extract.py
# → relecture humaine des JSON de seed/out/ (champs _a_relire, _skip)
uv run --project backend --env-file .env python scripts/seed/insert.py --approved-by <prénom>
```

L'insert est rejouable : relancer après correction remplace les recettes du
scan concerné (`origin=paper`, statut `approved`).

## Déploiement

Stack Docker Compose (Portainer « Git repository », images buildées sur l'hôte) :
`postgres` (pgvector) + `backend` (migrations au démarrage) + `frontend`
(nginx : statique + proxy `/api` et `/media`). Seul le front est publié
(`FRONT_PORT`), derrière un reverse proxy interne — voir
`deploy/traefik-cookbook.example.yml`. L'app est strictement interne
(LAN + VPN) : pas d'auth applicative en V1.

## Statut

🚧 En développement — session 1 « Fondations » : socle, profils, seed offline,
bibliothèque. Ce dépôt contient le code de l'application ; les documents de
conception et les données du foyer restent privés.
