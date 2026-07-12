"""Petit CLI d'administration.

Usage :
    uv run python -m app.cli llm-test                 # test texte (alias LITELLM_MODEL_TEXT)
    uv run python -m app.cli llm-test --image X.png   # test vision (alias LITELLM_MODEL_IMAGE)
    uv run python -m app.cli pipeline-backfill --recipe-ids 3 7 12   # calibration ciblée
    uv run python -m app.cli pipeline-backfill --only-missing        # backfill complet
"""

import argparse
import datetime as dt
import json

from app.db.base import SessionLocal


def _cmd_llm_test(args: argparse.Namespace) -> None:
    from app.api.admin import llm_test, llm_test_image

    db = SessionLocal()
    try:
        out = llm_test_image(db, args.image) if args.image else llm_test(db)
        print(json.dumps(out, ensure_ascii=False, indent=2))
    finally:
        db.close()


def _cmd_pipeline_backfill(args: argparse.Namespace) -> None:
    from sqlalchemy import exists, func, select

    from app.db.models import Adaptation, AiCallLog, Recipe, RecipeStatus
    from app.services.pipeline import run_recipe_pipeline

    started_at = dt.datetime.now(dt.UTC)
    with SessionLocal() as db:
        query = (
            select(Recipe.id, Recipe.title)
            .where(Recipe.status == RecipeStatus.approved)
            .order_by(Recipe.id)
        )
        if args.recipe_ids:
            query = query.where(Recipe.id.in_(args.recipe_ids))
        if args.only_missing:
            query = query.where(
                ~exists(select(Adaptation.id).where(Adaptation.recipe_id == Recipe.id))
            )
        rows = db.execute(query).all()
    if args.limit:
        rows = rows[: args.limit]
    if not rows:
        print("Rien à traiter.")
        return
    if args.dry_run:
        for rid, title in rows:
            print(f"#{rid}  {title}")
        print(f"{len(rows)} recette(s) — dry-run, aucun appel.")
        return

    failures = 0
    for i, (rid, title) in enumerate(rows, start=1):
        print(f"[{i}/{len(rows)}] #{rid} {title}", flush=True)
        with SessionLocal() as db:
            report = run_recipe_pipeline(db, rid)
        marks = []
        marks.append("notation ✓" if report.rating_done else "notation ✗")
        marks.append(
            "adaptations ✓ (" + ", ".join(report.adaptations_done) + ")"
            if report.adaptations_done
            else "adaptations ✗"
        )
        print("    " + " · ".join(marks))
        for err in report.errors:
            failures += 1
            print(f"    ⚠ {err}")

    with SessionLocal() as db:
        tokens_in, tokens_out, latency = db.execute(
            select(
                func.coalesce(func.sum(AiCallLog.tokens_in), 0),
                func.coalesce(func.sum(AiCallLog.tokens_out), 0),
                func.coalesce(func.sum(AiCallLog.latency_ms), 0),
            ).where(AiCallLog.created_at >= started_at)
        ).one()
    print(
        f"\nBilan : {len(rows)} recette(s), {failures} erreur(s) — "
        f"{tokens_in} tokens in / {tokens_out} tokens out, "
        f"{latency / 1000:.0f}s de latence LLM cumulée."
    )


def main() -> None:
    parser = argparse.ArgumentParser(prog="popote")
    sub = parser.add_subparsers(dest="command", required=True)

    t = sub.add_parser("llm-test", help="Appel LLM de bout en bout, journalisé dans ai_call_log")
    t.add_argument("--image", help="Chemin d'une image à extraire (test de l'alias vision)")

    b = sub.add_parser(
        "pipeline-backfill",
        help="Notation + adaptations des recettes approuvées (calibration puis backfill)",
    )
    b.add_argument("--recipe-ids", type=int, nargs="*", help="Recettes précises (calibration)")
    b.add_argument("--limit", type=int, help="Plafond de recettes traitées")
    b.add_argument(
        "--only-missing", action="store_true",
        help="Seulement les recettes sans aucune adaptation",
    )
    b.add_argument("--dry-run", action="store_true", help="Liste les cibles sans appeler le LLM")

    args = parser.parse_args()
    if args.command == "llm-test":
        _cmd_llm_test(args)
    elif args.command == "pipeline-backfill":
        _cmd_pipeline_backfill(args)


if __name__ == "__main__":
    main()
