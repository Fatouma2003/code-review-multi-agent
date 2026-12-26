"""Modèles propres à l'analyse de qualité."""

from __future__ import annotations

from pydantic import BaseModel, Field

from src.core.schemas import Finding


class QualityThresholds(BaseModel):
    """Seuils configurables des règles déterministes."""

    max_cyclomatic_complexity: int = Field(default=10, ge=1)
    max_function_lines: int = Field(default=50, ge=1)
    max_class_lines: int = Field(default=300, ge=1)
    min_duplicate_lines: int = Field(default=6, ge=3)
    max_duplicate_findings: int = Field(default=100, ge=1)


class QualityAnalysisResult(BaseModel):
    """Résultat consolidé de la comparaison BASE/HEAD."""

    findings: list[Finding] = Field(default_factory=list)
    files_analyzed: int = 0
    languages_analyzed: list[str] = Field(default_factory=list)
    unsupported_languages: list[str] = Field(default_factory=list)
    parse_errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    summary: str = ""

    def counts_by_status(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for finding in self.findings:
            key = finding.status.value
            counts[key] = counts.get(key, 0) + 1
        return counts
