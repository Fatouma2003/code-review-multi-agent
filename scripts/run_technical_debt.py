"""CLI d'analyse de dette technique : JSON local ou Pull Request GitHub."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path
from typing import Any

# Ajouter la racine du projet au chemin de recherche Python.
PROJECT_ROOT = Path(__file__).resolve().parents[1]

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.agents.technical_debt_agent.agent import TechnicalDebtAgent  # noqa: E402
from src.core.redaction import install_redacting_filter  # noqa: E402
from src.services.llm_service import get_llm  # noqa: E402

logger = logging.getLogger(__name__)


def load_json(path: str) -> Any:
    """Charge un fichier JSON UTF-8."""
    file_path = Path(path)

    if not file_path.is_file():
        raise FileNotFoundError(f"Fichier introuvable : {file_path}")

    return json.loads(file_path.read_text(encoding="utf-8"))


def save_result(result: Any, output_path: str | None) -> None:
    """Affiche le rapport et, si demandé, le sauvegarde."""
    report = result.model_dump_json(indent=2)

    print(report)

    if output_path:
        destination = Path(output_path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(report, encoding="utf-8")
        print(f"\nRapport sauvegardé : {destination}")


def run_json_mode(args: argparse.Namespace, llm: Any) -> int:
    """Mode historique : analyse de snapshots JSON."""
    base = load_json(args.base)
    head = load_json(args.head)

    if not isinstance(base, dict) or not isinstance(head, dict):
        raise ValueError("BASE et HEAD doivent être des objets JSON {chemin: contenu}.")

    changed = set(load_json(args.changed)) if args.changed else None

    result = TechnicalDebtAgent(llm).run(base, head, changed)
    save_result(result, args.output)

    return 0


def run_github_mode(args: argparse.Namespace, llm: Any) -> int:
    """Récupère une PR GitHub et lance l'analyse."""
    from src.services.github_service import GitHubService

    service = GitHubService()

    try:
        print(f"Préparation de la Pull Request : {args.pr}")

        data = service.prepare_pull_request(
            args.pr,
            workspace_name=args.workspace,
        )

        base_files = data["base_files"]
        head_files = data["head_files"]

        # Inclure les chemins avant et après un éventuel renommage.
        changed_files: set[str] = set()

        for change in data["git_changed_files"]:
            filename = change.get("filename")
            previous_filename = change.get("previous_filename")

            if filename:
                changed_files.add(filename)

            if previous_filename:
                changed_files.add(previous_filename)

        print("\n===== DONNÉES DE LA PULL REQUEST =====")
        print("PR :", data["pr"]["html_url"])
        print("Titre :", data["pr"]["title"])
        print("BASE :", data["base_sha"])
        print("HEAD :", data["head_sha"])
        print("Fichiers BASE extraits :", len(base_files))
        print("Fichiers HEAD extraits :", len(head_files))
        print("Fichiers modifiés :", len(changed_files))
        print("Langages détectés :", list(data["files_by_language"].keys()))

        if data["head_snapshot"]["extraction_errors"]:
            print(
                "Attention : erreurs d'extraction :",
                data["head_snapshot"]["extraction_errors"],
            )

        if data["head_snapshot"]["oversized_files"]:
            print(
                "Attention : fichiers trop volumineux :",
                data["head_snapshot"]["oversized_files"],
            )

        print("\n===== ANALYSE DE DETTE TECHNIQUE =====")

        result = TechnicalDebtAgent(llm).run(
            base_files,
            head_files,
            changed_files,
        )

        save_result(result, args.output)

        return 0

    finally:
        service.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Analyse de dette technique BASE/HEAD.")

    mode = parser.add_mutually_exclusive_group(required=True)

    mode.add_argument(
        "--pr",
        help="URL d'une Pull Request GitHub.",
    )

    mode.add_argument(
        "--base",
        help="JSON contenant les fichiers BASE (mode local).",
    )

    parser.add_argument(
        "--head",
        help="JSON contenant les fichiers HEAD (mode local).",
    )

    parser.add_argument(
        "--changed",
        help="JSON contenant une liste de chemins modifiés (mode local).",
    )

    parser.add_argument(
        "--workspace",
        help="Nom du dossier de travail pour le clonage GitHub.",
    )

    parser.add_argument(
        "--output",
        help="Chemin facultatif pour sauvegarder le rapport JSON.",
    )

    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(levelname)s - %(name)s - %(message)s",
    )
    install_redacting_filter()

    if args.pr is None and args.head is None:
        parser.error("--head est obligatoire lorsque --base est utilisé.")

    if args.pr is not None and args.head is not None:
        parser.error("--head ne doit pas être utilisé avec --pr.")

    if args.pr is not None and args.changed is not None:
        parser.error("--changed ne doit pas être utilisé avec --pr.")

    llm = get_llm()

    if llm is None:
        print(
            "Gemini non configuré : vérifiez GOOGLE_API_KEY et LLM_MODEL.",
            file=sys.stderr,
        )
        return 1

    try:
        if args.pr:
            return run_github_mode(args, llm)

        return run_json_mode(args, llm)

    except Exception as exc:
        logger.exception("Échec de l'analyse de dette technique")
        print(f"\nErreur : {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
