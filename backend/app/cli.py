"""Petit CLI d'administration.

Usage :
    uv run python -m app.cli llm-test              # test texte (alias LITELLM_MODEL_TEXT)
    uv run python -m app.cli llm-test --image X.png  # test vision (alias LITELLM_MODEL_IMAGE)
"""

import argparse
import json

from app.db.base import SessionLocal


def main() -> None:
    parser = argparse.ArgumentParser(prog="popote")
    sub = parser.add_subparsers(dest="command", required=True)
    t = sub.add_parser("llm-test", help="Appel LLM de bout en bout, journalisé dans ai_call_log")
    t.add_argument("--image", help="Chemin d'une image à extraire (test de l'alias vision)")
    args = parser.parse_args()

    if args.command == "llm-test":
        from app.api.admin import llm_test, llm_test_image

        db = SessionLocal()
        try:
            if args.image:
                out = llm_test_image(db, args.image)
            else:
                out = llm_test(db)
            print(json.dumps(out, ensure_ascii=False, indent=2))
        finally:
            db.close()


if __name__ == "__main__":
    main()
