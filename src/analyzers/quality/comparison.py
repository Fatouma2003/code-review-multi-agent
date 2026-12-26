
"""Comparaison des constats entre BASE et HEAD."""

from __future__ import annotations

import re
from collections.abc import Mapping

from src.analyzers.quality.analysis import QualityAnalyzer
from src.analyzers.quality.models import QualityAnalysisResult
from src.core.matching import pair_findings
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


_METRIC = re.compile(r"(?:complexity|lines)=(\d+)")


def _metric(finding: Finding) -> int | None:
    """Valeur numérique mesurée (complexité ou nombre de lignes), si le constat en porte une."""
    match = _METRIC.search(finding.evidence or "")
    return int(match.group(1)) if match else None


def _classify_pair(base: Finding, head: Finding) -> None:
    """Statut d'un constat présent des deux côtés : seule une hausse de la mesure est un aggravement.

    Une mesure en baisse mais toujours au-dessus du seuil reste « EXISTING » (amélioration
    partielle, signalée dans la description) ; ce n'est pas une régression de la PR.
    """  # noqa: E501
    head.base_state = base.evidence
    head.head_state = head.evidence
    before, after = _metric(base), _metric(head)
    if before is not None and after is not None and after > before:
        head.status = RegressionStatus.MODIFIED
        return
    head.status = RegressionStatus.EXISTING
    if before is not None and after is not None and after < before:
        head.description += (
            f" Mesure en baisse par rapport à BASE ({before} -> {after}) : amélioration partielle."
        )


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

    results: list[Finding] = []

    for pair in pair_findings(base_findings, head_findings):
        if pair.head is None and pair.base is not None:
            pair.base.status = RegressionStatus.FIXED
            pair.base.head_state = "absent"
            results.append(pair.base)
        elif pair.head is not None and pair.base is None:
            pair.head.status = RegressionStatus.NEW
            pair.head.base_state = "absent"
            results.append(pair.head)
        elif pair.head is not None and pair.base is not None:
            _classify_pair(pair.base, pair.head)
            results.append(pair.head)

    results.sort(key=lambda f: (f.file or "", f.line or 0, f.category, f.id))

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
        f"{sum(x.status == RegressionStatus.MODIFIED for x in results)} aggravé(s), "
        f"{sum(x.status == RegressionStatus.FIXED for x in results)} corrigé(s), "
        f"{sum(x.status == RegressionStatus.EXISTING for x in results)} préexistant(s)."
    )

    return QualityAnalysisResult(
        findings=results,
        files_analyzed=len(supported_paths),
        languages_analyzed=languages,
        unsupported_languages=unsupported,
        parse_errors=sorted(set(base_errors + head_errors)),
        summary=summary,
    )
