"""Modèles de configuration et de résultats de l'analyse de sécurité."""

from __future__ import annotations

from pydantic import BaseModel, Field

from src.core.schemas import Finding

LOCAL_RULES_CONFIG = "config/semgrep/local_rules.yaml"


class SecurityRules(BaseModel):
    """Configuration des limites de l'analyse de sécurité."""

    max_file_size_kb: int = Field(default=500, ge=1)
    max_findings: int = Field(default=500, ge=1)
    semgrep_timeout_seconds: int = Field(default=120, ge=1)
    include_secrets: bool = True
    include_sast: bool = True
    # Configurations Semgrep explicites (fichiers/dossiers de règles locaux ou packs du registre).
    # Si renseigné, remplace la configuration locale par défaut (config/semgrep/local_rules.yaml).
    semgrep_configs: list[str] | None = None
    # Un secret exposé détecté avec une confiance HIGH par Semgrep est classé CRITICAL
    # (sinon HIGH, et la règle de décision « alerte critique » ne pourrait jamais se déclencher).
    escalate_secrets_to_critical: bool = True

    def configured_rules(self) -> list[str]:
        """Configurations Semgrep effectivement utilisées.

        Priorité : configurations explicites (``SEMGREP_CONFIGS`` ou argument) ; sinon règles
        locales hors ligne fournies avec le projet. Les packs du registre doivent être demandés
        explicitement (``p/security-audit``, ``p/secrets``) car ils exigent le réseau.
        """
        if self.semgrep_configs:
            return list(self.semgrep_configs)
        if not (self.include_sast or self.include_secrets):
            return []
        return [LOCAL_RULES_CONFIG]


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
