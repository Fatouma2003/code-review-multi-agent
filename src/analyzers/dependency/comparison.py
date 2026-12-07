"""Comparaison des graphes BASE/HEAD et détection des régressions architecturales."""

from __future__ import annotations

from collections.abc import Mapping
from fnmatch import fnmatch

import networkx as nx

from src.analyzers.dependency.graph_builder import DependencyGraph
from src.analyzers.dependency.models import DependencyRules, ImpactSummary
from src.core.schemas import Confidence, Finding, RegressionStatus, Severity, make_finding_id

AGENT = "dependency_analyst"
TOOL = "Tree-sitter + NetworkX"
MAX_LISTED_EDGES = 200


def _finding(
    key: str,
    *,
    category: str,
    severity: Severity,
    title: str,
    description: str,
    status: RegressionStatus,
    file: str | None = None,
    line: int | None = None,
    language: str | None = None,
    evidence: str = "",
    base_state: str | None = None,
    head_state: str | None = None,
    recommendation: str = "",
) -> Finding:
    return Finding(
        id=make_finding_id("DEP", category, key),
        agent=AGENT,
        language=language,
        file=file,
        line=line,
        category=category,
        severity=severity,
        title=title,
        description=description,
        evidence=evidence,
        tool=TOOL,
        status=status,
        base_state=base_state,
        head_state=head_state,
        recommendation=recommendation,
        confidence=Confidence.CONFIRMED,
    )


def _edges(graph: DependencyGraph) -> set[tuple[str, str]]:
    return {(a, b) for a, b in graph.graph.edges if a != b}


def _edge_line(graph: DependencyGraph, edge: tuple[str, str]) -> int | None:
    return graph.graph.edges[edge].get("line") if graph.graph.has_edge(*edge) else None


def _edge_raw(graph: DependencyGraph, edge: tuple[str, str]) -> str:
    return graph.graph.edges[edge].get("raw", "") if graph.graph.has_edge(*edge) else ""


# ------------------------------------------------------------------ cycles de dépendances


def _cycles(graph: DependencyGraph) -> list[frozenset[str]]:
    """Composantes fortement connexes de plus d'un fichier = ensembles cycliques."""
    simple = nx.DiGraph((a, b) for a, b in graph.graph.edges if a != b)
    return sorted(
        (frozenset(c) for c in nx.strongly_connected_components(simple) if len(c) > 1),
        key=lambda c: sorted(c),
    )


def _cycle_path(graph: DependencyGraph, nodes: frozenset[str]) -> list[str]:
    sub = graph.graph.subgraph(nodes)
    try:
        edges = nx.find_cycle(sub)
    except nx.NetworkXNoCycle:
        return sorted(nodes)
    return [edges[0][0], *(target for _, target in edges)]


def _cycle_findings(
    base: DependencyGraph, head: DependencyGraph, changed: set[str]
) -> list[Finding]:
    findings: list[Finding] = []
    base_cycles, head_cycles = _cycles(base), _cycles(head)
    base_edges = _edges(base)

    for cycle in head_cycles:
        previous = [b for b in base_cycles if b & cycle]
        path = _cycle_path(head, cycle)
        arrow = " -> ".join(path)
        folders = {n.rpartition("/")[0] for n in cycle}
        severity = Severity.HIGH if len(folders) > 1 else Severity.MEDIUM
        new_edges = sorted(
            e for e in _edges(head) if e[0] in cycle and e[1] in cycle and e not in base_edges
        )
        anchor = new_edges[0] if new_edges else (path[0], path[1])
        common = dict(
            category="circular_dependency",
            file=anchor[0],
            line=_edge_line(head, anchor),
            language=head.languages.get(anchor[0]),
            evidence=f"Cycle : {arrow}",
            recommendation=(
                "Casser le cycle (inversion de dépendance, interface commune ou extraction "
                "du code partagé dans un module tiers)."
            ),
        )
        key = "|".join(sorted(cycle))
        if not previous:
            findings.append(
                _finding(
                    key,
                    severity=severity,
                    title="Nouvelle dépendance circulaire",
                    description=f"La Pull Request introduit un cycle entre {len(cycle)} fichiers.",
                    status=RegressionStatus.NEW,
                    base_state="aucun cycle",
                    head_state=f"cycle de {len(cycle)} fichiers",
                    **common,
                )
            )
        elif len(previous) == 1 and previous[0] == cycle:
            if cycle & changed:
                findings.append(
                    _finding(
                        key,
                        severity=Severity.LOW,
                        title="Dépendance circulaire préexistante",
                        description="Un cycle déjà présent dans BASE touche des fichiers modifiés.",
                        status=RegressionStatus.EXISTING,
                        base_state=f"cycle de {len(cycle)} fichiers",
                        head_state=f"cycle de {len(cycle)} fichiers",
                        **common,
                    )
                )
        else:
            size_before = max(len(b) for b in previous)
            grew = len(cycle) > size_before
            findings.append(
                _finding(
                    key,
                    severity=severity if grew else Severity.LOW,
                    title="Dépendance circulaire étendue"
                    if grew
                    else "Dépendance circulaire réduite",
                    description=(f"Le cycle passe de {size_before} à {len(cycle)} fichiers."),
                    status=RegressionStatus.MODIFIED,
                    base_state=f"cycle de {size_before} fichiers",
                    head_state=f"cycle de {len(cycle)} fichiers",
                    **common,
                )
            )

    for cycle in base_cycles:
        if not any(cycle & h for h in head_cycles):
            findings.append(
                _finding(
                    "|".join(sorted(cycle)),
                    category="circular_dependency",
                    severity=Severity.LOW,
                    title="Dépendance circulaire corrigée",
                    description=f"Un cycle de {len(cycle)} fichiers présent dans BASE a disparu.",
                    status=RegressionStatus.FIXED,
                    file=sorted(cycle)[0],
                    language=base.languages.get(sorted(cycle)[0]),
                    evidence="Cycle : " + " -> ".join(_cycle_path(base, cycle)),
                    base_state=f"cycle de {len(cycle)} fichiers",
                    head_state="aucun cycle",
                )
            )
    return findings


# --------------------------------------------------------------- violations de couches


def _layer_of(path: str, rules: DependencyRules) -> str | None:
    for layer in rules.layers:
        if any(fnmatch(path, pattern) for pattern in layer.patterns):
            return layer.name
    return None


def _violation(
    source_layer: str | None, target_layer: str | None, rules: DependencyRules
) -> str | None:
    """Raison de la violation de la règle configurée, ou None si la dépendance est permise."""
    if source_layer is None or target_layer is None or source_layer == target_layer:
        return None
    for rule in rules.forbidden:
        if rule.source == source_layer and rule.target == target_layer:
            return rule.reason or f"Règle : {source_layer} ne doit pas dépendre de {target_layer}"
    allowed = rules.allowed.get(source_layer)
    if allowed is not None and target_layer not in allowed:
        permitted = ", ".join(allowed) or "aucune couche"
        return f"Règle : {source_layer} ne peut dépendre que de {permitted}"
    return None


def _violations(graph: DependencyGraph, rules: DependencyRules) -> dict[tuple[str, str], str]:
    found = {}
    for edge in _edges(graph):
        reason = _violation(_layer_of(edge[0], rules), _layer_of(edge[1], rules), rules)
        if reason:
            found[edge] = reason
    return found


def _layer_findings(
    base: DependencyGraph, head: DependencyGraph, rules: DependencyRules, changed: set[str]
) -> list[Finding]:
    if not rules.layers:
        return []
    base_v, head_v = _violations(base, rules), _violations(head, rules)
    findings = []
    for edge in sorted(set(base_v) | set(head_v)):
        in_base, in_head = edge in base_v, edge in head_v
        source, target = edge
        layers = f"{_layer_of(source, rules)} -> {_layer_of(target, rules)}"
        reason = head_v.get(edge) or base_v[edge]
        status = (
            RegressionStatus.NEW
            if in_head and not in_base
            else RegressionStatus.FIXED
            if in_base and not in_head
            else RegressionStatus.EXISTING
        )
        if status == RegressionStatus.EXISTING and not ({source, target} & changed):
            continue
        graph = head if in_head else base
        findings.append(
            _finding(
                f"{source}>{target}",
                category="architecture_violation",
                severity=Severity.LOW if status == RegressionStatus.FIXED else Severity.MEDIUM,
                title={
                    RegressionStatus.NEW: "Violation de couche architecturale introduite",
                    RegressionStatus.FIXED: "Violation de couche architecturale corrigée",
                }.get(status, "Violation de couche architecturale préexistante"),
                description=f"{source} dépend de {target} ({layers}). {reason}",
                status=status,
                file=source,
                line=_edge_line(graph, edge),
                language=graph.languages.get(source),
                evidence=f"{source} -> {target} via `{_edge_raw(graph, edge)}`",
                base_state="dépendance présente" if in_base else "dépendance absente",
                head_state="dépendance présente" if in_head else "dépendance absente",
                recommendation="Passer par une couche autorisée ou revoir la règle obsolète.",
            )
        )
    return findings


# ----------------------------------------------------------------------------- couplage


def _coupling_findings(
    base: DependencyGraph, head: DependencyGraph, rules: DependencyRules
) -> list[Finding]:
    findings = []
    for label, degree, threshold in (
        (
            "fan_out",
            lambda g, n: g.graph.out_degree(n) if n in g.graph else 0,
            rules.fan_out_warning,
        ),
        ("fan_in", lambda g, n: g.graph.in_degree(n) if n in g.graph else 0, rules.fan_in_warning),
    ):
        for node in sorted(head.graph.nodes):
            before, after = degree(base, node), degree(head, node)
            if after < threshold:
                continue
            if before < threshold:
                status, severity = RegressionStatus.NEW, Severity.MEDIUM
            elif after - before >= rules.coupling_increase:
                status, severity = RegressionStatus.MODIFIED, Severity.LOW
            else:
                continue
            what = "dépend de" if label == "fan_out" else "est utilisé par"
            findings.append(
                _finding(
                    f"{label}:{node}",
                    category="high_coupling",
                    severity=severity,
                    title="Couplage élevé"
                    if status == RegressionStatus.NEW
                    else "Couplage en hausse",
                    description=(
                        f"{node} {what} {after} fichiers (seuil {threshold}, BASE : {before})."
                    ),
                    status=status,
                    file=node,
                    language=head.languages.get(node),
                    evidence=f"{label} : BASE={before}, HEAD={after}",
                    base_state=f"{label}={before}",
                    head_state=f"{label}={after}",
                    recommendation="Découper le composant ou ajouter une façade (couplage).",
                )
            )
    return findings


# ------------------------------------------------------------------ imports interdits


def _matches_prefix(module: str, prefix: str) -> bool:
    return module == prefix or module.startswith(
        tuple(prefix + sep for sep in (".", "/", "\\", "::"))
    )


def _forbidden_import_findings(
    base: DependencyGraph, head: DependencyGraph, rules: DependencyRules, changed: set[str]
) -> list[Finding]:
    findings = []
    for path in sorted(head.external):
        for module, line in sorted(head.external[path].items()):
            if not any(_matches_prefix(module, prefix) for prefix in rules.forbidden_imports):
                continue
            existed = module in base.external.get(path, {})
            if existed and path not in changed:
                continue
            findings.append(
                _finding(
                    f"{path}:{module}",
                    category="forbidden_dependency",
                    severity=Severity.MEDIUM,
                    title="Dépendance externe interdite",
                    description=f"{path} importe `{module}`, interdit par la configuration.",
                    status=RegressionStatus.EXISTING if existed else RegressionStatus.NEW,
                    file=path,
                    line=line,
                    language=head.languages.get(path),
                    evidence=f"import de `{module}` ligne {line}",
                    base_state="présent" if existed else "absent",
                    head_state="présent",
                    recommendation="Retirer cette dépendance ou revoir la configuration.",
                )
            )
    return findings


# ------------------------------------------------------- fichiers supprimés et impact


def _deleted_file_findings(
    base: DependencyGraph,
    head: DependencyGraph,
    base_files: Mapping[str, str],
    head_files: Mapping[str, str],
) -> list[Finding]:
    """Fichier supprimé alors qu'un fichier inchangé l'importait encore dans BASE."""
    findings = []
    deleted = sorted(n for n in base.graph.nodes if n not in head_files)
    for removed in deleted:
        for dependent in sorted(base.graph.predecessors(removed)):
            if dependent not in head_files or head_files[dependent] != base_files.get(dependent):
                continue  # le dépendant a été modifié ou supprimé : on ne peut pas conclure
            findings.append(
                _finding(
                    f"{dependent}>{removed}",
                    category="broken_dependency",
                    severity=Severity.HIGH,
                    title="Fichier supprimé encore référencé",
                    description=f"{removed} est supprimé mais {dependent} (inchangé) l'importe.",
                    status=RegressionStatus.NEW,
                    file=dependent,
                    line=_edge_line(base, (dependent, removed)),
                    language=base.languages.get(dependent),
                    evidence=(
                        f"{dependent} -> {removed} via `{_edge_raw(base, (dependent, removed))}`"
                    ),
                    base_state="import résolu",
                    head_state="cible supprimée",
                    recommendation="Mettre à jour l'import ou restaurer le fichier supprimé.",
                )
            )
    return findings


def compute_impact(
    head: DependencyGraph, changed: set[str], rules: DependencyRules
) -> tuple[ImpactSummary, list[Finding]]:
    """Fichiers qui dépendent (directement ou non) des fichiers modifiés."""
    present = sorted(f for f in changed if f in head.graph)
    direct: set[str] = set()
    transitive: set[str] = set()
    findings = []
    for path in present:
        parents = set(head.graph.predecessors(path)) - {path}
        ancestors = nx.ancestors(head.graph, path) - {path}
        direct |= parents
        transitive |= ancestors
        if len(ancestors) >= rules.impact_warning:
            findings.append(
                _finding(
                    f"impact:{path}",
                    category="change_impact",
                    severity=Severity.LOW,
                    title="Fichier modifié à fort impact",
                    description=f"{len(ancestors)} fichiers dépendent de {path}.",
                    status=RegressionStatus.UNKNOWN,
                    file=path,
                    language=head.languages.get(path),
                    evidence=f"{len(parents)} dépendants directs, {len(ancestors)} au total",
                    head_state=f"{len(ancestors)} dépendants",
                    recommendation="Vérifier les fichiers dépendants et leurs tests.",
                )
            )
    summary = ImpactSummary(
        changed_files=present,
        direct_dependents=sorted(direct - set(present)),
        transitive_dependents=len(transitive - set(present)),
    )
    return summary, findings


def structural_changes(base: DependencyGraph, head: DependencyGraph) -> dict[str, list[str]]:
    added = sorted(_edges(head) - _edges(base))
    removed = sorted(_edges(base) - _edges(head))
    return {
        "added_files": sorted(set(head.graph.nodes) - set(base.graph.nodes)),
        "removed_files": sorted(set(base.graph.nodes) - set(head.graph.nodes)),
        "added_edges": [f"{a} -> {b}" for a, b in added[:MAX_LISTED_EDGES]],
        "removed_edges": [f"{a} -> {b}" for a, b in removed[:MAX_LISTED_EDGES]],
    }


def compare_graphs(
    base: DependencyGraph,
    head: DependencyGraph,
    rules: DependencyRules,
    changed: set[str],
    base_files: Mapping[str, str],
    head_files: Mapping[str, str],
) -> list[Finding]:
    """Tous les constats de régression architecturale, triés du plus grave au moins grave."""
    findings = [
        *_cycle_findings(base, head, changed),
        *_layer_findings(base, head, rules, changed),
        *_forbidden_import_findings(base, head, rules, changed),
        *_deleted_file_findings(base, head, base_files, head_files),
        *_coupling_findings(base, head, rules),
    ]
    order = {Severity.CRITICAL: 0, Severity.HIGH: 1, Severity.MEDIUM: 2, Severity.LOW: 3}
    return sorted(findings, key=lambda f: (order[f.severity], f.category, f.file or "", f.id))
