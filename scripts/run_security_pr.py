"""CLI d'analyse de sécurité : snapshots JSON locaux ou Pull Request GitHub."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.agents.security_agent.agent import SecurityAgent  # noqa: E402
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
    """Affiche et sauvegarde le rapport JSON."""
    report = result.model_dump_json(indent=2)
    print(report)

    if output_path:
        destination = Path(output_path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(report, encoding="utf-8")
        print(f"\nRapport sauvegardé : {destination}")


def display_summary(result: Any) -> None:
    """Affiche un résumé lisible des résultats."""
    print("\n===== RÉSUMÉ DE L'ANALYSE DE SÉCURITÉ =====")
    print("Fichiers analysés :", result.files_analyzed)
    print("Langages analysés :", result.languages_analyzed)
    print("Langages non pris en charge :", result.unsupported_languages)
    print("Constats détectés :", len(result.findings))
    print("Constats par statut :", result.counts_by_status())
    print("Constats par gravité :", result.counts_by_severity())
    print("Règles exécutées :", result.rules_executed)

    if result.parse_errors:
        print("\nErreurs de parsing :")
        for error in result.parse_errors:
            print("-", error)

    if result.analysis_errors:
        print("\nErreurs d'analyse :")
        for error in result.analysis_errors:
            print("-", error)

    print("\nSynthèse Gemini :")
    print(result.summary)


def run_json_mode(args: argparse.Namespace, llm: Any) -> int:
    """Analyse deux snapshots JSON locaux."""
    base = load_json(args.base)
    head = load_json(args.head)

    if not isinstance(base, dict) or not isinstance(head, dict):
        raise ValueError("BASE et HEAD doivent être des objets JSON {chemin: contenu}.")

    if not all(
        isinstance(path, str) and isinstance(content, str)
        for snapshot in (base, head)
        for path, content in snapshot.items()
    ):
        raise ValueError("Chaque snapshot doit contenir des chemins et contenus textuels.")

    changed = set(load_json(args.changed)) if args.changed else None

    result = SecurityAgent(llm).run(base, head, changed)

    display_summary(result)
    save_result(result, args.output)

    return 0


def run_github_mode(args: argparse.Namespace, llm: Any) -> int:
    """Récupère une Pull Request GitHub et lance l'analyse."""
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
                "\nAttention : erreurs d'extraction :",
                data["head_snapshot"]["extraction_errors"],
            )

        if data["head_snapshot"]["oversized_files"]:
            print(
                "\nAttention : fichiers trop volumineux :",
                data["head_snapshot"]["oversized_files"],
            )

        print("\n===== ANALYSE DE SÉCURITÉ =====")

        result = SecurityAgent(llm).run(
            base_files,
            head_files,
            changed_files,
        )

        display_summary(result)
        save_result(result, args.output)

        return 0

    finally:
        service.close()


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Analyse de sécurité BASE/HEAD avec Semgrep et Gemini."
    )

    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--pr", help="URL d'une Pull Request GitHub.")
    source.add_argument("--base", help="Snapshot JSON BASE.")

    parser.add_argument("--head", help="Snapshot JSON HEAD.")
    parser.add_argument("--changed", help="Liste JSON des fichiers modifiés.")
    parser.add_argument("--workspace", help="Nom du workspace temporaire.")
    parser.add_argument("--output", help="Chemin du rapport JSON.")

    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    install_redacting_filter()

    if args.base and not args.head:
        parser.error("--head est obligatoire avec --base.")

    try:
        llm = get_llm()

        if llm is None:
            print("ERREUR : service Gemini non initialisé.")
            return 1

        if args.pr:
            return run_github_mode(args, llm)

        return run_json_mode(args, llm)

    except Exception as exc:
        logger.exception("Échec de l'analyse de sécurité.")
        print(f"\nERREUR : {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
