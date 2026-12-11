
"""Comparaison des constats entre BASE et HEAD."""

from __future__ import annotations

from collections.abc import Mapping

from src.analyzers.quality.analysis import QualityAnalyzer
from src.analyzers.quality.models import QualityAnalysisResult
from src.core.schemas import Finding, RegressionStatus

EXTENSIONS = {
    "py": "python",
    "js": "javascript",
    "jsx": "javascript",
    "mjs": "javascript",
    "cjs": "javascript",
    "ts": "typescript",
    "tsx": "typescript",
    "java": "java",
    "c": "c",
    "h": "c",
    "cpp": "cpp",
    "cc": "cpp",
    "cxx": "cpp",
    "hpp": "cpp",
    "hh": "cpp",
    "hxx": "cpp",
    "cs": "csharp",
    "go": "go",
    "php": "php",
    "rb": "ruby",
    "rs": "rust",
}


def _language_for_path(path: str) -> str | None:
    suffix = path.lower().rsplit(".", 1)[-1] if "." in path else ""
    return EXTENSIONS.get(suffix)


def _normalize_path(path: str) -> str:
    """Normalise les séparateurs pour comparer les chemins."""
    return path.replace("\\", "/")


def _key(finding: Finding) -> tuple[str, str, str]:
    return finding.category, finding.file or "", finding.title


def compare_quality(
    base_files: Mapping[str, str],
    head_files: Mapping[str, str],
    analyzer: QualityAnalyzer,
    changed_files: set[str] | None = None,
) -> QualityAnalysisResult:
    """Compare BASE/HEAD et conserve aussi les dettes corrigées dans le rapport."""

    base_langs = {p: _language_for_path(p) for p in base_files}
    head_langs = {p: _language_for_path(p) for p in head_files}

    if changed_files is None:
        # Mode analyse complète : comportement historique.
        base_findings, base_errors = analyzer.analyze(base_files, base_langs)
        head_findings, head_errors = analyzer.analyze(head_files, head_langs)

        scope_paths = set(base_files) | set(head_files)

    else:
        # Mode Pull Request : seuls les fichiers modifiés sont analysés.
        changed = {_normalize_path(path) for path in changed_files}

        base_targets = {
            path for path in base_files
            if _normalize_path(path) in changed
        }
        head_targets = {
            path for path in head_files
            if _normalize_path(path) in changed
        }

        base_findings, base_errors = analyzer.analyze(
            base_files,
            base_langs,
            target_files=base_targets,
        )

        head_findings, head_errors = analyzer.analyze(
            head_files,
            head_langs,
            target_files=head_targets,
        )

        scope_paths = base_targets | head_targets

    base_map = {_key(item): item for item in base_findings}
    head_map = {_key(item): item for item in head_findings}

    results: list[Finding] = []

    # Constats présents dans HEAD.
    for key, head in head_map.items():
        previous = base_map.get(key)

        if previous is None:
            head.status = RegressionStatus.NEW
            head.base_state = "absent"
        else:
            head.base_state = previous.evidence
            head.head_state = head.evidence

            head.status = (
                RegressionStatus.MODIFIED
                if previous.evidence != head.evidence
                else RegressionStatus.EXISTING
            )

        results.append(head)

    # Constats présents dans BASE mais absents de HEAD.
    for key, previous in base_map.items():
        if key not in head_map:
            previous.status = RegressionStatus.FIXED
            previous.head_state = "absent"
            results.append(previous)

    # Métadonnées limitées au périmètre de la PR en mode ciblé.
    supported_paths = {
        path for path in scope_paths
        if _language_for_path(path) is not None
    }

    languages = sorted(
        {
            _language_for_path(path)
            for path in supported_paths
            if _language_for_path(path)
        }
    )

    unsupported = sorted(
        {
            f".{path.rsplit('.', 1)[-1]}"
            for path in scope_paths
            if _language_for_path(path) is None
        }
    )

    summary = (
        f"{len(results)} constat(s) de dette technique : "
        f"{sum(x.status == RegressionStatus.NEW for x in results)} nouveau(x), "
        f"{sum(x.status == RegressionStatus.MODIFIED for x in results)} aggravé(s)/modifié(s), "
        f"{sum(x.status == RegressionStatus.FIXED for x in results)} corrigé(s)."
    )

    return QualityAnalysisResult(
        findings=results,
        files_analyzed=len(supported_paths),
        languages_analyzed=languages,
        unsupported_languages=unsupported,
        parse_errors=sorted(set(base_errors + head_errors)),
        summary=summary,
    )
