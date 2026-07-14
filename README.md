<p align="center">
  <img src="design_system/assets/banner.png" alt="Popote — cuisine pour votre foyer" width="820">
</p>

<p align="center"><b>Livre de recettes familial supervisé par IA, auto-hébergé.</b></p>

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

Prérequis : Docker (et, pour lancer hors conteneur : [uv](https://docs.astral.sh/uv/), Node ≥ 20).

Le plus simple — toute la stack en dév (hot-reload back & front, ports exposés) :

```bash
# .env : renseigner les accès LiteLLM (le reste a des défauts dans le compose)
docker compose up -d --build
# Front → http://localhost:5173 (Vite + HMR) · API → http://localhost:8000/api/docs
# PG    → localhost:5433 (accès direct : psql, tests)
```

Hors conteneur (au besoin) :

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

## Pipeline d'intelligence (notation + adaptations)

À l'entrée d'une recette en bibliothèque (création par brief, seed, édition par
prompt), un job d'arrière-plan la **note** sur les critères actifs du catalogue
(A–E justifiés) et génère les **adaptations par membre + foyer** (`suitability`
`ok`/`adaptable`/`not_ok`, substitutions, justifications) qui alimentent les
badges « pour qui ça marche ». Un changement d'états/objectifs d'un membre
re-juge toute la bibliothèque. Suivi des jobs : `GET /api/admin/jobs`.

```bash
# Backfill/re-jugement manuel (depuis backend/)
uv run --env-file ../.env python -m app.cli pipeline-backfill --recipe-ids 3 7   # ciblé
uv run --env-file ../.env python -m app.cli pipeline-backfill --only-missing     # le reste
```

L'écran **Adapter** ne fait aucun appel LLM : il résout les adaptations
stockées selon « qui mange » (fusion, `safety` prime, prorata des portions).

## Évals sécurité

Les tests déterministes (régression du prompt d'adaptation, fusion Adapter)
tournent à chaque CI. Le jeu d'évals contre le vrai LLM (lait cru, saumon fumé,
tartare, tiramisu, œuf cru…) se lance à la demande :

```bash
RUN_LLM_EVALS=1 uv run --env-file ../.env pytest -m llm_eval -v
```

En CI, le job `safety-evals` ne tourne que si la variable de dépôt
`RUN_LLM_EVALS` vaut `1` (LiteLLM joignable + secrets configurés).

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

Deux fichiers Compose : `docker-compose.yml` (dév, ci-dessus) et
**`docker-compose.prod.yml`** (prod) — `postgres` (pgvector) + `backend`
(migrations au démarrage) + `frontend` (nginx : statique + proxy `/api` et
`/media`). Seul le front est publié (`FRONT_PORT`), à placer derrière un reverse
proxy (exemple dans `deploy/`). Usage interne, sans auth applicative en V1.

## Statut

🚧 En développement — session 2 « Intelligence » : création par brief,
notation, adaptations par profil, Adapter sans LLM, mode cuisine, évals
sécurité. Ce dépôt contient le code de l'application ; les documents de
conception et les données du foyer restent privés.
