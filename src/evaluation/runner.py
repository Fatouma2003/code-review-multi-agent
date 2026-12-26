"""Exécution des agents sur un échantillon isolé (un fichier avant/après).

Les analyses sont les mêmes fonctions déterministes que celles du workflow (`compare_quality`,
`compare_security`) : l'évaluation mesure donc bien le comportement réel des agents, sans appel LLM
(gratuit, reproductible). Une erreur d'un agent est enregistrée comme telle : elle n'est jamais
comptée comme « aucun constat ».

L'agent des dépendances n'est pas exécuté ici : un graphe de dépendances n'a de sens qu'avec le
dépôt complet, que CodeReviewer ne fournit pas (un seul fichier par échantillon).
"""

from __future__ import annotations

import logging
from collections.abc import Callable

from src.analyzers.quality.analysis import QualityAnalyzer
from src.analyzers.quality.comparison import compare_quality
from src.analyzers.security.analysis import SecurityAnalyzer
from src.analyzers.security.comparison import compare_security
from src.core.schemas import Finding
from src.evaluation.schemas import AgentOutcome, PredictedFinding
from src.evaluation.taxonomy import map_finding_category

logger = logging.getLogger(__name__)

AGENT_DEBT = "technical_debt"
AGENT_SECURITY = "security"


# Les agents rédigent en français alors que CodeReviewer est en anglais : sans pont linguistique,
# la similarité lexicale entre « Complexité excessive » et « too complex » est quasi nulle.
# Chaque catégorie interne reçoit donc une glose anglaise, ajoutée au texte comparé. C'est une
# hypothèse de méthode explicite (voir docs/EVALUATION_CODEREVIEWER.md) ; un scoreur multilingue
# ou un juge LLM peut la remplacer.
ENGLISH_GLOSS = {
    "complexity": "function too complex, high cyclomatic complexity, simplify nested conditions",
    "long_function": "function too long, split it into smaller functions, extract method",
    "large_class": "class too large, too many responsibilities, split the class",
    "code_duplication": "duplicated code, copy paste, extract common function to avoid duplication",
    "injection": "injection vulnerability, sanitize untrusted input, sql injection",
    "exposed_secret": "hardcoded secret, credential, password or token in source code",
    "crypto": "weak cryptography, insecure hash algorithm, encryption",
    "cryptography": "weak cryptography, insecure hash algorithm, encryption",
    "insecure_configuration": "insecure configuration, disabled tls verification, security",
    "authentication": "authentication or authorization problem, security",
    "deserialization": "unsafe deserialization of untrusted data, security",
    "security": "security vulnerability, insecure code",
}


def finding_text(finding: Finding) -> str:
    parts = [finding.title, finding.description, finding.recommendation]
    text = ". ".join(p.strip() for p in parts if p and p.strip())
    gloss = ENGLISH_GLOSS.get(finding.category)
    return f"{text}. {gloss}" if gloss else text


def to_predicted(sample_id: str, agent: str, finding: Finding) -> PredictedFinding:
    return PredictedFinding(
        sample_id=sample_id,
        finding_id=finding.id,
        agent=agent,
        raw_category=finding.category,
        category=map_finding_category(agent, finding.category),
        path=finding.file,
        start_line=finding.line,
        end_line=finding.end_line or finding.line,
        severity=str(finding.severity),
        status=str(finding.status),
        text=finding_text(finding),
    )


class StaticAgentRunner:
    """Agents Dette technique et Sécurité, sans LLM."""

    def __init__(
        self,
        quality_analyzer: QualityAnalyzer | None = None,
        security_analyzer: SecurityAnalyzer | None = None,
        agents: tuple[str, ...] = (AGENT_DEBT, AGENT_SECURITY),
    ) -> None:
        self.agents = agents
        self._quality = quality_analyzer or QualityAnalyzer()
        self._security_factory: Callable[[], SecurityAnalyzer] = (
            (lambda: security_analyzer) if security_analyzer else SecurityAnalyzer
        )
        self._security: SecurityAnalyzer | None = None

    def with_agents(self, agents: tuple[str, ...] | list[str]) -> StaticAgentRunner:
        """Retourne un runner neuf exécutant seulement le sous-ensemble d'agents demandé.

        Les analyseurs configurés sont conservés (mêmes règles Semgrep) ; c'est ce runner qui
        exécute réellement le workflow d'ablation, sans retirer de constats après coup.
        """
        clone = StaticAgentRunner(
            quality_analyzer=self._quality,
            security_analyzer=self._security,
            agents=tuple(agents),
        )
        clone._security_factory = self._security_factory
        return clone

    def run(self, sample_id: str, path: str, old_code: str, new_code: str) -> AgentOutcome:
        base, head, changed = {path: old_code}, {path: new_code}, {path}
        outcome = AgentOutcome(sample_id=sample_id)

        if AGENT_DEBT in self.agents:
            try:
                result = compare_quality(base, head, self._quality, changed)
                outcome.findings += [
                    to_predicted(sample_id, AGENT_DEBT, f) for f in result.findings
                ]
            except Exception as exc:  # noqa: BLE001
                outcome.agent_errors[AGENT_DEBT] = f"{type(exc).__name__}: {exc}"

        if AGENT_SECURITY in self.agents:
            try:
                if self._security is None:
                    self._security = self._security_factory()
                result = compare_security(base, head, self._security, changed)
                outcome.findings += [
                    to_predicted(sample_id, AGENT_SECURITY, f) for f in result.findings
                ]
            except Exception as exc:  # noqa: BLE001
                outcome.agent_errors[AGENT_SECURITY] = f"{type(exc).__name__}: {exc}"
        return outcome
