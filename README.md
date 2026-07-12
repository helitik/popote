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

## Statut

🚧 En développement. Ce dépôt contient le code de l'application ; les documents
de conception et les données du foyer restent privés.
