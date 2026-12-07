
"""Exécute l'Analyste-Dépendances sur deux commits réels d'un dépôt Git local.

Le script ne construit ni n'exécute le code du dépôt analysé : il lit uniquement
les arbres Git et les contenus des fichiers source.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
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
    paths = git(
        repo,
        "ls-tree",
        "-r",
        "--name-only",
        "-z",
        commit,
    ).decode("utf-8", errors="replace").split("\0")

    detected = detector.detect(paths)

    source_paths = {
        path
        for files in detected.files_by_language.values()
        for path in files
    }

    source_paths.update(
        path
        for files in detected.unsupported_files.values()
        for path in files
    )

    result: dict[str, str] = {}

    for path in sorted(source_paths):
        try:
            content = git(repo, "show", f"{commit}:{path}")

            if len(content) > MAX_FILE_BYTES:
                continue

            result[path] = content.decode("utf-8", errors="replace")

        except subprocess.CalledProcessError:
            # Un fichier inaccessible est ignoré avec prudence.
            continue

    return result


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Teste l'Analyste-Dépendances sur une PR "
            "(commits BASE et HEAD)."
        )
    )

    parser.add_argument(
        "--repo",
        type=Path,
        required=True,
        help="Chemin du dépôt Git local",
    )

    parser.add_argument(
        "--base",
        required=True,
        help="SHA du commit de base de la PR",
    )

    parser.add_argument(
        "--head",
        required=True,
        help="SHA du commit HEAD de la PR",
    )

    parser.add_argument(
        "--output",
        type=Path,
        default=Path("reports/dependency_pr_report.json"),
        help="Chemin du rapport JSON",
    )

    args = parser.parse_args()

    # 1. Initialisation obligatoire de Gemini.
    try:
        llm = get_llm()

    except LLMError as exc:
        parser.error(f"Impossible d'initialiser Gemini : {exc}")

    if llm is None:
        parser.error(
            "Gemini n'est pas configuré. Vérifie LLM_PROVIDER, "
            "LLM_MODEL et GOOGLE_API_KEY dans le fichier .env."
        )

    print("Connexion Gemini initialisée.")

    # 2. Vérification du dépôt Git.
    repo = args.repo.resolve()

    if not (repo / ".git").exists():
        parser.error(
            f"Le chemin ne semble pas être un dépôt Git : {repo}"
        )

    # 3. Vérification et résolution des SHA.
    try:
        base_sha = git(
            repo,
            "rev-parse",
            "--verify",
            f"{args.base}^{{commit}}",
        ).decode().strip()

        head_sha = git(
            repo,
            "rev-parse",
            "--verify",
            f"{args.head}^{{commit}}",
        ).decode().strip()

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

    except subprocess.CalledProcessError as exc:
        parser.error(
            f"Erreur Git lors de la vérification des commits : {exc}"
        )

    print(f"Commit BASE : {base_sha}")
    print(f"Commit HEAD : {head_sha}")
    print(f"Fichiers modifiés : {len(changed)}")

    # 4. Récupération des fichiers source.
    detector = LanguageDetector()

    try:
        base_files = source_files_at(repo, base_sha, detector)
        head_files = source_files_at(repo, head_sha, detector)

    except subprocess.CalledProcessError as exc:
        parser.error(f"Impossible de récupérer les fichiers Git : {exc}")

    print(f"Fichiers source BASE : {len(base_files)}")
    print(f"Fichiers source HEAD : {len(head_files)}")

    # 5. Configuration et exécution de l'agent.
    rules_path = ROOT / "config" / "architecture_rules.yaml"

    agent = DependencyAgent(
        registry=build_default_registry(),
        rules=load_rules(rules_path),
        llm=llm,
    )

    print("Lancement de l'analyse des dépendances...")

    # L'analyse échoue explicitement si Gemini ne répond pas
    # correctement ou retourne un JSON invalide.
    result = agent.run(
        base_files,
        head_files,
        changed_files=changed,
    )

    # 6. Génération du rapport JSON uniquement après validation.
    report = {
        "repository": str(repo),
        "base_commit": base_sha,
        "head_commit": head_sha,
        "changed_files_count": len(changed),
        "source_files_base": len(base_files),
        "source_files_head": len(head_files),
        "result": result.model_dump(mode="json"),
    }

    args.output.parent.mkdir(parents=True, exist_ok=True)

    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    # 7. Affichage du résultat.
    print("\n" + "=" * 60)
    print("RÉSULTAT DE L'ANALYSE DES DÉPENDANCES")
    print("=" * 60)

    print(result.summary)
    print(f"\nConstats : {len(result.findings)}")
    print(f"Rapport : {args.output.resolve()}")

    for finding in result.findings:
        print(
            f"[{finding.severity.value}/{finding.status.value}] "
            f"{finding.category} — "
            f"{finding.file or '-'}: {finding.title}"
        )

        if finding.explanation:
            print(f"  Explication Gemini : {finding.explanation}")

    if result.unsupported_languages:
        print(
            "Langages non analysés :",
            result.unsupported_languages,
        )

    if result.warnings:
        print(
            "Avertissements :",
            *result.warnings,
            sep="\n- ",
        )

    print("\nAnalyse terminée avec succès.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
