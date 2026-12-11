"""Exécute l'Analyste-Dépendances sur une PR GitHub ou un dépôt Git local."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.agents.dependency_agent.agent import DependencyAgent  # noqa: E402
from src.analyzers.dependency.models import load_rules  # noqa: E402
from src.language_engine.detector import LanguageDetector  # noqa: E402
from src.language_engine.registry import build_default_registry  # noqa: E402
from src.services.llm_service import LLMError, get_llm  # noqa: E402

MAX_FILE_BYTES = 500 * 1024


def git(repo: Path, *args: str) -> bytes:
    """Exécute une commande Git et retourne sa sortie."""
    completed = subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
    )
    return completed.stdout


def source_files_at(
    repo: Path,
    commit: str,
    detector: LanguageDetector,
) -> dict[str, str]:
    """Récupère les fichiers source présents dans un commit."""
    paths = (
        git(
            repo,
            "ls-tree",
            "-r",
            "--name-only",
            "-z",
            commit,
        )
        .decode("utf-8", errors="replace")
        .split("\0")
    )

    detected = detector.detect(paths)

    source_paths = {path for files in detected.files_by_language.values() for path in files}

    source_paths.update(path for files in detected.unsupported_files.values() for path in files)

    result: dict[str, str] = {}

    for path in sorted(source_paths):
        try:
            content = git(repo, "show", f"{commit}:{path}")

            if len(content) > MAX_FILE_BYTES:
                continue

            result[path] = content.decode("utf-8", errors="replace")

        except subprocess.CalledProcessError:
            continue

    return result


def changed_paths_from_git(changes: list[dict[str, Any]]) -> set[str]:
    """Construit l'ensemble des chemins modifiés depuis le diff Git."""
    changed: set[str] = set()

    for change in changes:
        filename = change.get("filename")
        previous_filename = change.get("previous_filename")

        if filename:
            changed.add(filename)

        if previous_filename:
            changed.add(previous_filename)

    return changed


def run_local_mode(args: argparse.Namespace) -> dict[str, Any]:
    """Prépare les fichiers depuis un dépôt Git local."""
    repo = args.repo.resolve()

    if not (repo / ".git").exists():
        raise ValueError(f"Le chemin ne semble pas être un dépôt Git : {repo}")

    try:
        base_sha = git(repo, "rev-parse", "--verify", f"{args.base}^{{commit}}").decode().strip()

        head_sha = git(repo, "rev-parse", "--verify", f"{args.head}^{{commit}}").decode().strip()

        changed = set(
            git(
                repo,
                "diff",
                "--name-only",
                "-z",
                base_sha,
                head_sha,
            )
            .decode("utf-8", errors="replace")
            .split("\0")
        ) - {""}

        detector = LanguageDetector()
        base_files = source_files_at(repo, base_sha, detector)
        head_files = source_files_at(repo, head_sha, detector)

    except subprocess.CalledProcessError as exc:
        raise RuntimeError(f"Erreur Git lors de la préparation : {exc}") from exc

    return {
        "repository_path": repo,
        "base_sha": base_sha,
        "head_sha": head_sha,
        "base_files": base_files,
        "head_files": head_files,
        "changed_files": changed,
        "pr": None,
        "files_by_language": {},
        "unsupported_files": {},
    }


def run_github_mode(args: argparse.Namespace) -> dict[str, Any]:
    """Prépare les fichiers depuis une Pull Request GitHub."""
    from src.services.github_service import GitHubService

    service = GitHubService()

    try:
        print(f"Préparation de la Pull Request : {args.pr}")

        data = service.prepare_pull_request(
            args.pr,
            workspace_name=args.workspace,
        )

        changed = changed_paths_from_git(data["git_changed_files"])

        # Vérification de cohérence entre GitHub API et le diff Git.
        api_changed = {item["filename"] for item in data["changed_files"] if item.get("filename")}

        if api_changed != changed:
            print(
                "AVERTISSEMENT : les chemins modifiés via GitHub API "
                "et Git diff ne sont pas strictement identiques."
            )

        data["changed_files_set"] = changed

        return data

    finally:
        service.close()


def save_report(
    args: argparse.Namespace,
    data: dict[str, Any],
    result: Any,
) -> Path:
    """Enregistre le rapport JSON."""
    report = {
        "repository": str(data["repository_path"]),
        "pull_request": args.pr,
        "base_commit": data["base_sha"],
        "head_commit": data["head_sha"],
        "changed_files_count": len(data["changed_files_set"]),
        "source_files_base": len(data["base_files"]),
        "source_files_head": len(data["head_files"]),
        "files_by_language": data.get("files_by_language", {}),
        "unsupported_files": data.get("unsupported_files", {}),
        "result": result.model_dump(mode="json"),
    }

    args.output.parent.mkdir(parents=True, exist_ok=True)

    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    return args.output.resolve()


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Analyse des dépendances d'une PR GitHub ou de commits locaux."
    )

    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--pr",
        help="URL d'une Pull Request GitHub.",
    )
    mode.add_argument(
        "--repo",
        type=Path,
        help="Chemin du dépôt Git local.",
    )

    parser.add_argument("--base", help="SHA du commit BASE.")
    parser.add_argument("--head", help="SHA du commit HEAD.")
    parser.add_argument(
        "--workspace",
        help="Nom du dossier de travail pour le clonage GitHub.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("reports/dependency_pr_report.json"),
        help="Chemin du rapport JSON.",
    )

    args = parser.parse_args()

    if args.pr and (args.base or args.head):
        parser.error("--base et --head ne sont pas utilisés avec --pr.")

    if args.repo and (not args.base or not args.head):
        parser.error("Le mode local nécessite --repo, --base et --head.")

    # Initialisation obligatoire de Gemini.
    try:
        llm = get_llm()
    except LLMError as exc:
        parser.error(f"Impossible d'initialiser Gemini : {exc}")

    if llm is None:
        parser.error(
            "Gemini n'est pas configuré. Vérifie LLM_PROVIDER, "
            "LLM_MODEL et GOOGLE_API_KEY dans .env."
        )

    print("Connexion Gemini initialisée.")

    try:
        if args.pr:
            data = run_github_mode(args)
        else:
            data = run_local_mode(args)

        changed = data.get("changed_files_set")
        if changed is None:
            changed = data["changed_files"]

        print(f"\nDépôt : {data['repository_path']}")
        print(f"Commit BASE : {data['base_sha']}")
        print(f"Commit HEAD : {data['head_sha']}")
        print(f"Fichiers modifiés : {len(changed)}")
        print(f"Fichiers source BASE : {len(data['base_files'])}")
        print(f"Fichiers source HEAD : {len(data['head_files'])}")

        # Configuration et exécution de l'agent.
        rules_path = ROOT / "config" / "architecture_rules.yaml"

        agent = DependencyAgent(
            registry=build_default_registry(),
            rules=load_rules(rules_path),
            llm=llm,
        )

        print("\nLancement de l'analyse des dépendances...")

        # Gemini est obligatoire à chaque exécution de l'agent.
        result = agent.run(
            data["base_files"],
            data["head_files"],
            changed_files=changed,
        )

        report_path = save_report(args, data, result)

        print("\n" + "=" * 60)
        print("RÉSULTAT DE L'ANALYSE DES DÉPENDANCES")
        print("=" * 60)

        print(result.summary)
        print(f"\nConstats : {len(result.findings)}")
        print(f"Rapport : {report_path}")

        for finding in result.findings:
            print(
                f"[{finding.severity.value}/{finding.status.value}] "
                f"{finding.category} — "
                f"{finding.file or '-'}: {finding.title}"
            )

            if finding.explanation:
                print(f"  Explication Gemini : {finding.explanation}")

        if result.unsupported_languages:
            print("Langages non analysés :", result.unsupported_languages)

        if result.warnings:
            print("Avertissements :", *result.warnings, sep="\n- ")

        print("\nAnalyse terminée avec succès.")
        return 0

    except Exception as exc:
        print(f"\nÉCHEC de l'analyse : {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
