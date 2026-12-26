"""Comparaison des constats de sécurité entre BASE et HEAD."""

from __future__ import annotations

from collections.abc import Mapping

from src.analyzers.security.analysis import SecurityAnalyzer
from src.analyzers.security.models import SecurityAnalysisResult
from src.core.matching import pair_findings
from src.core.schemas import Finding, RegressionStatus


def _normalize_path(path: str | None) -> str:
    """Normalise les séparateurs et les préfixes relatifs."""
    normalized = (path or "").replace("\\", "/")

    while normalized.startswith("./"):
        normalized = normalized[2:]

    return normalized


def compare_security(
    base_files: Mapping[str, str],
    head_files: Mapping[str, str],
    analyzer: SecurityAnalyzer,
    changed_files: set[str] | None = None,
) -> SecurityAnalysisResult:
    """Compare les vulnérabilités de BASE et HEAD.

    Si changed_files est fourni, seuls les fichiers concernés par la PR
    sont analysés. None conserve l'analyse complète historique.
    """

    if changed_files is None:
        base_scope = dict(base_files)
        head_scope = dict(head_files)
        changed = None
    else:
        changed = {_normalize_path(path) for path in changed_files}

        base_scope = {
            path: content
            for path, content in base_files.items()
            if _normalize_path(path) in changed
        }
        head_scope = {
            path: content
            for path, content in head_files.items()
            if _normalize_path(path) in changed
        }

    # Les fichiers ajoutés sont absents de BASE.
    # Les fichiers supprimés sont absents de HEAD.
    # Une panne de l'analyseur (Semgrep absent, timeout, erreur d'exécution) ne doit pas
    # interrompre toute la revue : elle est isolée par côté et exposée dans analysis_errors.
    run_errors: list[str] = []

    def _safe_analyze(scope: Mapping[str, str], label: str) -> SecurityAnalysisResult:
        try:
            return analyzer.analyze(scope)
        except Exception as exc:  # noqa: BLE001 - isolation d'un analyseur externe
            message = f"Analyse de sécurité {label} indisponible : {exc}"
            run_errors.append(message)
            result = SecurityAnalysisResult(analysis_errors=[message])
            return result

    base_result = _safe_analyze(base_scope, "BASE")
    head_result = _safe_analyze(head_scope, "HEAD")

    def in_scope(finding: Finding) -> bool:
        return (
            changed is None
            or _normalize_path(finding.file) in changed
        )

    # Défense supplémentaire : aucun constat hors périmètre ne doit
    # être conservé, même si un analyseur retourne un résultat inattendu.
    base_findings = [
        finding for finding in base_result.findings if in_scope(finding)
    ]
    head_findings = [
        finding for finding in head_result.findings if in_scope(finding)
    ]

    results: list[Finding] = []

    # Appariement un pour un (règle + fichier + contenu du code visé), indépendant des lignes :
    # deux occurrences d'une même règle dans un fichier restent deux constats distincts, et une
    # occurrence ajoutée par la PR est toujours NEW, même si le fichier en contenait déjà une.
    for pair in pair_findings(base_findings, head_findings):
        head, previous = pair.head, pair.base
        if head is None and previous is not None:
            previous.status = RegressionStatus.FIXED
            previous.base_state = previous.evidence
            previous.head_state = "absent"
            results.append(previous)
        elif head is not None and previous is None:
            head.status = RegressionStatus.NEW
            head.base_state = "absent"
            head.head_state = head.evidence
            results.append(head)
        elif head is not None and previous is not None:
            head.base_state = previous.evidence
            head.head_state = head.evidence
            head.status = RegressionStatus.EXISTING if pair.exact else RegressionStatus.MODIFIED
            results.append(head)

    results.sort(key=lambda f: (_normalize_path(f.file), f.line or 0, f.id))

    # Nombre de chemins distincts dans le périmètre analysé.
    all_paths = {
        _normalize_path(path)
        for path in set(base_scope) | set(head_scope)
    }

    languages = sorted(
        set(base_result.languages_analyzed)
        | set(head_result.languages_analyzed)
    )

    unsupported = sorted(
        set(base_result.unsupported_languages)
        | set(head_result.unsupported_languages)
    )

    analysis_errors = sorted(
        set(base_result.analysis_errors)
        | set(head_result.analysis_errors)
        | set(run_errors)
    )

    rules_executed = sorted(
        set(base_result.rules_executed)
        | set(head_result.rules_executed)
    )

    parse_errors = sorted(
        set(base_result.parse_errors)
        | set(head_result.parse_errors)
    )

    new_count = sum(f.status == RegressionStatus.NEW for f in results)
    modified_count = sum(f.status == RegressionStatus.MODIFIED for f in results)
    fixed_count = sum(f.status == RegressionStatus.FIXED for f in results)
    existing_count = sum(f.status == RegressionStatus.EXISTING for f in results)
    unknown_count = sum(f.status == RegressionStatus.UNKNOWN for f in results)

    summary = (
        f"{len(results)} constat(s) de sécurité : "
        f"{new_count} nouveau(x), "
        f"{modified_count} modifié(s), "
        f"{fixed_count} corrigé(s), "
        f"{existing_count} existant(s), "
        f"{unknown_count} à attribuer."
    )

    return SecurityAnalysisResult(
        findings=results,
        files_analyzed=len(all_paths),
        languages_analyzed=languages,
        unsupported_languages=unsupported,
        parse_errors=parse_errors,
        analysis_errors=analysis_errors,
        rules_executed=rules_executed,
        summary=summary,
    )
