"""Analyse de dépendances BASE/HEAD : point d'entrée déterministe (sans LLM)."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from importlib import metadata

from src.analyzers.dependency.comparison import (
    compare_graphs,
    compute_impact,
    structural_changes,
)
from src.analyzers.dependency.graph_builder import (
    DEFAULT_MAX_FILE_BYTES,
    DependencyGraph,
    build_graph,
    load_extension_map,
    make_language_resolver,
)
from src.analyzers.dependency.models import DependencyAnalysisResult, DependencyRules, GraphStats
from src.analyzers.dependency.resolver import normalize_path
from src.core.schemas import RegressionStatus
from src.language_engine.registry import AdapterRegistry


def _stats(graph: DependencyGraph) -> GraphStats:
    import networkx as nx

    simple = nx.DiGraph((a, b) for a, b in graph.graph.edges if a != b)
    cycles = sum(1 for c in nx.strongly_connected_components(simple) if len(c) > 1)
    return GraphStats(
        files=graph.graph.number_of_nodes(),
        edges=graph.graph.number_of_edges(),
        external_modules=len(graph.external_modules()),
        cycles=cycles,
    )


def _tool_versions() -> dict[str, str]:
    versions = {}
    for package in ("networkx", "tree-sitter", "pydantic"):
        try:
            versions[package] = metadata.version(package)
        except metadata.PackageNotFoundError:
            versions[package] = "inconnue"
    return versions


def _merge_unsupported(*graphs: DependencyGraph) -> dict[str, list[str]]:
    merged: dict[str, set[str]] = {}
    for graph in graphs:
        for language, paths in graph.unsupported.items():
            merged.setdefault(language, set()).update(paths)
    return {language: sorted(paths) for language, paths in sorted(merged.items())}


def build_summary(result: DependencyAnalysisResult) -> str:
    """Résumé factuel (calculé à partir des constats, jamais généré par un modèle)."""
    new = [f for f in result.findings if f.status == RegressionStatus.NEW]
    fixed = [f for f in result.findings if f.status == RegressionStatus.FIXED]
    parts = [
        f"{len(new)} régression(s) architecturale(s) introduite(s) par la PR",
        f"{len(fixed)} problème(s) corrigé(s)",
        f"{len(result.impact.changed_files)} fichier(s) modifié(s) analysé(s) "
        f"avec {result.impact.transitive_dependents} dépendant(s) potentiellement impacté(s)",
    ]
    if result.unsupported_languages:
        parts.append("langages non pris en charge : " + ", ".join(result.unsupported_languages))
    return " ; ".join(parts) + "."


def analyze_dependencies(
    base_files: Mapping[str, str],
    head_files: Mapping[str, str],
    registry: AdapterRegistry,
    rules: DependencyRules | None = None,
    changed_files: set[str] | None = None,
    language_of: Callable[[str], str | None] | None = None,
    max_file_bytes: int = DEFAULT_MAX_FILE_BYTES,
) -> DependencyAnalysisResult:
    """Compare l'architecture de BASE et de HEAD.

    `base_files` et `head_files` associent un chemin à son contenu (états exacts des commits).
    `changed_files` : fichiers modifiés par la PR ; calculés par comparaison de contenu si absents.
    """
    rules = rules or DependencyRules()
    language_of = language_of or make_language_resolver(load_extension_map())
    base_files = {normalize_path(p): c for p, c in base_files.items()}
    head_files = {normalize_path(p): c for p, c in head_files.items()}
    if changed_files is None:
        changed = {p for p, c in head_files.items() if base_files.get(p) != c}
        changed |= set(base_files) - set(head_files)
    else:
        changed = {normalize_path(p) for p in changed_files}

    base = build_graph(base_files, registry, language_of, max_file_bytes)
    head = build_graph(head_files, registry, language_of, max_file_bytes)

    findings = compare_graphs(base, head, rules, changed, base_files, head_files)
    impact, impact_findings = compute_impact(head, changed, rules)

    result = DependencyAnalysisResult(
        findings=[*findings, *impact_findings],
        base_stats=_stats(base),
        head_stats=_stats(head),
        impact=impact,
        new_external_modules=sorted(head.external_modules() - base.external_modules()),
        structural_changes=structural_changes(base, head),
        unsupported_languages=_merge_unsupported(base, head),
        skipped_files=sorted(set(base.skipped) | set(head.skipped)),
        warnings=sorted(set(base.warnings) | set(head.warnings)),
        tool_versions=_tool_versions(),
    )
    result.summary = build_summary(result)
    return result
