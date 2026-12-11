"""Modèles de configuration et de résultats de l'analyse de sécurité."""

from __future__ import annotations

from pydantic import BaseModel, Field

from src.core.schemas import Finding


class SecurityRules(BaseModel):
    """Configuration des limites de l'analyse de sécurité."""

    max_file_size_kb: int = Field(default=500, ge=1)
    max_findings: int = Field(default=500, ge=1)
    semgrep_timeout_seconds: int = Field(default=120, ge=1)
    include_secrets: bool = True
    include_sast: bool = True


class SecurityAnalysisResult(BaseModel):
    """Résultat consolidé de l'analyse de sécurité BASE/HEAD."""

    findings: list[Finding] = Field(default_factory=list)
    files_analyzed: int = 0
    languages_analyzed: list[str] = Field(default_factory=list)
    unsupported_languages: list[str] = Field(default_factory=list)
    parse_errors: list[str] = Field(default_factory=list)
    analysis_errors: list[str] = Field(default_factory=list)
    rules_executed: list[str] = Field(default_factory=list)
    summary: str = ""

    def counts_by_status(self) -> dict[str, int]:
        """Compte les constats par statut de comparaison."""
        counts: dict[str, int] = {}

        for finding in self.findings:
            key = finding.status.value
            counts[key] = counts.get(key, 0) + 1

        return counts

    def counts_by_severity(self) -> dict[str, int]:
        """Compte les constats par niveau de gravité."""
        counts: dict[str, int] = {}

        for finding in self.findings:
            key = finding.severity.value
            counts[key] = counts.get(key, 0) + 1

        return counts
