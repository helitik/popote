"""Seed offline — étape 1 : PDF scannés → vision LLM → JSON relisibles.

Pour chaque PDF du dossier seed/ :
  1. rendu des pages en images (pdftoppm / poppler) ;
  2. appels au modèle multimodal (LITELLM_MODEL_IMAGE) par lots de pages
     chevauchants, schéma `SeedExtractionResult` (docs/05, RecipeExtraction
     + plage de pages) ;
  3. écriture d'un JSON par recette dans seed/out/<pdf>/ (gitignoré),
     champs incertains signalés pour la relecture humaine ;
  4. sanity-check anti-mauvais-alias : une extraction massivement vide est
     suspecte (l'alias texte ignore les images en silence — docs/04).

Usage (depuis la racine du repo) :
    uv run --project backend --env-file .env python scripts/seed/extract.py [--pdf plat.pdf]

Relecture : éditer/supprimer les JSON de seed/out/, puis lancer insert.py.
"""

import argparse
import base64
import datetime as dt
import json
import re
import subprocess
import tempfile
import time
import unicodedata
from pathlib import Path

from common import REPO_ROOT, slugify  # noqa: I001 — bootstrap sys.path avant les imports app

from app.config import get_settings
from app.db.models import AiFunction
from app.llm.client import LlmClient
from app.llm.prompts import EXTRACTION_PROMPT_VERSION, SEED_EXTRACTION_SYSTEM
from app.schemas.extraction import SeedExtractionResult

BATCH_SIZE = 5
OVERLAP = 1
DPI = 110

_STOPWORDS = r"\b(recette|de|la|le|du|des|d|par|a|au|aux|et|pour)\b"


def dedup_key(title: str) -> str:
    """Clé de dédoublonnage entre lots chevauchants : accents, stopwords et
    préfixes « Recette de… » neutralisés (le modèle varie le titre d'un lot à l'autre)."""
    s = unicodedata.normalize("NFD", title.lower())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    s = re.sub(r"[^a-z0-9]+", " ", s)
    s = re.sub(_STOPWORDS, " ", s)
    return " ".join(s.split())


def render_pages(pdf: Path, workdir: Path) -> list[Path]:
    subprocess.run(
        ["pdftoppm", "-png", "-r", str(DPI), str(pdf), str(workdir / "page")],
        check=True,
    )
    return sorted(workdir.glob("page-*.png"))


def page_number(path: Path) -> int:
    return int(path.stem.split("-")[-1])


def batches(pages: list[Path]) -> list[list[Path]]:
    if not pages:
        return []
    out, start = [], 0
    while start < len(pages):
        out.append(pages[start : start + BATCH_SIZE])
        if start + BATCH_SIZE >= len(pages):
            break
        start += BATCH_SIZE - OVERLAP
    return out


def batch_messages(batch: list[Path]) -> list[dict]:
    content: list[dict] = [
        {
            "type": "text",
            "text": (
                "Voici des pages scannées d'une collection de recettes. "
                f"Pages {page_number(batch[0])} à {page_number(batch[-1])}. "
                "Extrais toutes les recettes présentes."
            ),
        }
    ]
    for page in batch:
        raw = base64.b64encode(page.read_bytes()).decode()
        content.append({"type": "text", "text": f"— Page {page_number(page)} :"})
        content.append(
            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{raw}"}}
        )
    return [
        {"role": "system", "content": SEED_EXTRACTION_SYSTEM},
        {"role": "user", "content": content},
    ]


def log_call(out_dir: Path, record: dict) -> None:
    with open(out_dir / "_calls.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def extract_pdf(client: LlmClient, pdf: Path, out_root: Path) -> dict:
    pdf_slug = slugify(pdf.stem)
    out_dir = out_root / pdf_slug
    out_dir.mkdir(parents=True, exist_ok=True)

    recipes: list[dict] = []
    seen_titles: set[str] = set()
    notes: list[str] = []
    with tempfile.TemporaryDirectory() as tmp:
        pages = render_pages(pdf, Path(tmp))
        print(f"→ {pdf.name} : {len(pages)} pages, {len(batches(pages))} lots")
        for i, batch in enumerate(batches(pages), 1):
            span = f"p{page_number(batch[0])}-{page_number(batch[-1])}"
            start = time.monotonic()
            try:
                result = client.structured_call(
                    function=AiFunction.extraction,
                    schema=SeedExtractionResult,
                    messages=batch_messages(batch),
                    model=get_settings().litellm_model_image,
                    prompt_version=EXTRACTION_PROMPT_VERSION,
                    use_tool=False,
                )
            except Exception as e:
                print(f"  ✗ lot {i} ({span}) : {e}")
                log_call(out_root, {"pdf": pdf.name, "batch": span, "error": str(e)})
                notes.append(f"Lot {span} en échec : {e}")
                continue
            latency = round(time.monotonic() - start, 1)
            fresh = []
            for r in result.recipes:
                key = dedup_key(r.title)
                if key in seen_titles:  # doublon dû au chevauchement de lots
                    continue
                seen_titles.add(key)
                fresh.append(r)
            print(f"  ✓ lot {i} ({span}) : {len(fresh)} recette(s) en {latency}s")
            if result.notes:
                notes.append(f"Lot {span} : {result.notes}")
            log_call(
                out_root,
                {
                    "pdf": pdf.name,
                    "batch": span,
                    "recipes": [r.title for r in fresh],
                    "latency_s": latency,
                    "notes": result.notes,
                },
            )
            recipes.extend(r.model_dump(mode="json") for r in fresh)

    # Sanity-check anti-mauvais-alias (docs/04) : extraction vide = suspecte.
    if not recipes:
        print(
            f"  ⚠ AUCUNE recette extraite de {pdf.name} — vérifier LITELLM_MODEL_IMAGE "
            "(l'alias texte ignore les images en silence)."
        )

    for n, recipe in enumerate(
        sorted(recipes, key=lambda r: (r["page_start"], r["page_end"])), 1
    ):
        # Les livres impriment souvent les titres en capitales → casse de phrase.
        title = recipe["title"].strip()
        letters = [c for c in title if c.isalpha()]
        if letters and sum(c.isupper() for c in letters) / len(letters) > 0.8:
            recipe["title"] = title[:1].upper() + title[1:].lower()
        # Champs de tête pensés pour la relecture humaine.
        reviewed = {
            "_source_pdf": pdf.name,
            "_pages": f"{recipe['page_start']}-{recipe['page_end']}",
            "_a_relire": recipe.get("uncertain_fields") or [],
            "_skip": False,
            **recipe,
        }
        path = out_dir / f"{n:02d}-{slugify(recipe['title'])}.json"
        path.write_text(
            json.dumps(reviewed, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    index = {
        "pdf": pdf.name,
        "pdf_path": str(pdf.relative_to(REPO_ROOT)),
        "extracted_at": dt.datetime.now(dt.UTC).isoformat(),
        "prompt_version": EXTRACTION_PROMPT_VERSION,
        "recipe_count": len(recipes),
        "notes": notes,
    }
    (out_dir / "_index.json").write_text(
        json.dumps(index, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return index


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pdf", help="Un seul PDF (nom de fichier dans seed/)")
    parser.add_argument("--seed-dir", default=str(REPO_ROOT / "seed"))
    parser.add_argument("--out", default=str(REPO_ROOT / "seed" / "out"))
    args = parser.parse_args()

    seed_dir = Path(args.seed_dir)
    out_root = Path(args.out)
    out_root.mkdir(parents=True, exist_ok=True)
    pdfs = [seed_dir / args.pdf] if args.pdf else sorted(seed_dir.glob("*.pdf"))
    if not pdfs:
        raise SystemExit(f"Aucun PDF dans {seed_dir}")

    client = LlmClient()
    summary = [extract_pdf(client, pdf, out_root) for pdf in pdfs]
    total = sum(s["recipe_count"] for s in summary)
    print(f"\n{total} recette(s) extraites → {out_root}")
    print("Relire/corriger les JSON (champs _a_relire), puis lancer insert.py.")


if __name__ == "__main__":
    main()
