"""Modèles de l'analyse de dépendances : règles configurables et résultat."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import yaml
from pydantic import BaseModel, Field

from src.core.schemas import Finding


class Layer(BaseModel):
    """Couche architecturale : un nom et des motifs de chemins (fnmatch, `*` traverse les `/`)."""

    name: str
    patterns: list[str]


class ForbiddenDependency(BaseModel):
    source: str = Field(alias="from")
    target: str = Field(alias="to")
    reason: str = ""

    model_config = {"populate_by_name": True}


class DependencyRules(BaseModel):
    """Règles configurables. Par défaut aucune règle de couches n'est imposée."""

    layers: list[Layer] = Field(default_factory=list)
    forbidden: list[ForbiddenDependency] = Field(default_factory=list)
    allowed: dict[str, list[str]] = Field(default_factory=dict)
    forbidden_imports: list[str] = Field(default_factory=list)  # préfixes de modules externes
    fan_out_warning: int = 15
    fan_in_warning: int = 25
    coupling_increase: int = 3
    impact_warning: int = 20  # dépendants transitifs d'un fichier modifié


def load_rules(path: str | Path | None) -> DependencyRules:
    """Charge les règles depuis un YAML ; fichier absent ou vide -> règles par défaut."""
    if path is None or not Path(path).is_file():
        return DependencyRules()
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    return DependencyRules.model_validate(data)


class GraphStats(BaseModel):
    files: int = 0
    edges: int = 0
    external_modules: int = 0
    cycles: int = 0


class ImpactSummary(BaseModel):
    changed_files: list[str] = Field(default_factory=list)
    direct_dependents: list[str] = Field(default_factory=list)
    transitive_dependents: int = 0


class DependencyAnalysisResult(BaseModel):
    """Résultat complet de l'Analyste-Dépendances."""

    agent: str = "dependency_analyst"
    findings: list[Finding] = Field(default_factory=list)
    base_stats: GraphStats = Field(default_factory=GraphStats)
    head_stats: GraphStats = Field(default_factory=GraphStats)
    impact: ImpactSummary = Field(default_factory=ImpactSummary)
    new_external_modules: list[str] = Field(default_factory=list)
    structural_changes: dict[str, list[str]] = Field(default_factory=dict)
    unsupported_languages: dict[str, list[str]] = Field(default_factory=dict)
    skipped_files: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    summary: str = ""
    tool_versions: dict[str, str] = Field(default_factory=dict)
    analyzed_at: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
