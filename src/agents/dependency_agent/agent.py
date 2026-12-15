
"""Agent Analyste-Dépendances : analyse déterministe et interprétation obligatoire par LLM."""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping

from src.agents.dependency_agent.prompts import SYSTEM_PROMPT, USER_PROMPT
from src.analyzers.dependency.analysis import analyze_dependencies
from src.analyzers.dependency.models import DependencyAnalysisResult, DependencyRules
from src.core.schemas import Finding
from src.language_engine.registry import AdapterRegistry, build_default_registry
from src.services.llm_service import BaseLLM, LLMError

logger = logging.getLogger(__name__)

MAX_EXPLAINED_FINDINGS = 25
MAX_FIELD_CHARS = 400


class DependencyAgentError(RuntimeError):
    """Erreur empêchant la validation de l'analyse des dépendances."""


def _clip(text: str | None) -> str:
    return (text or "")[:MAX_FIELD_CHARS]


def _findings_payload(findings: list[Finding], max_chars: int) -> str:
    """Construit un JSON compact des constats, sans transmettre le code source."""
    payload: list[dict[str, object]] = []

    for finding in findings[:MAX_EXPLAINED_FINDINGS]:
        payload.append(
            {
                "id": finding.id,
                "severity": finding.severity.value,
                "status": finding.status.value,
                "category": finding.category,
                "title": finding.title,
                "file": finding.file,
                "description": _clip(finding.description),
                "evidence": _clip(finding.evidence),
            }
        )

        if len(json.dumps(payload, ensure_ascii=False)) > max_chars:
            payload.pop()
            break

    return json.dumps(payload, ensure_ascii=False)


def _parse_llm_answer(raw: str) -> tuple[dict[str, str], str]:
    """Valide et extrait les explications et le résumé de Gemini."""
    start, end = raw.find("{"), raw.rfind("}")

    if start == -1 or end <= start:
        raise ValueError("Réponse Gemini sans objet JSON valide")

    data = json.loads(raw[start : end + 1])

    if not isinstance(data, dict):
        raise ValueError("La réponse Gemini n'est pas un objet JSON")

    explanations = data.get("explanations")

    if not isinstance(explanations, dict):
        raise ValueError("Le champ explanations doit être un objet JSON")

    if not all(
        isinstance(key, str) and isinstance(value, str)
        for key, value in explanations.items()
    ):
        raise ValueError(
            "Les explications doivent associer des identifiants à des textes"
        )

    overall = data.get("overall")

    if not isinstance(overall, str) or not overall.strip():
        raise ValueError("Le champ overall doit contenir une synthèse non vide")

    return explanations, overall


class DependencyAgent:
    """Analyse les dépendances et exige une interprétation réussie du LLM."""

    def __init__(
        self,
        llm: BaseLLM,
        registry: AdapterRegistry | None = None,
        rules: DependencyRules | None = None,
        max_context_chars: int = 12000,
    ) -> None:
        if llm is None:
            raise ValueError(
                "Une instance LLM est obligatoire pour DependencyAgent"
            )

        self.registry = registry or build_default_registry()
        self.llm = llm
        self.rules = rules or DependencyRules()
        self.max_context_chars = max_context_chars

    def prepare(
        self,
        base_files: Mapping[str, str],
        head_files: Mapping[str, str],
        changed_files: set[str] | None = None,
    ) -> DependencyAnalysisResult:
        """Ex?cute uniquement l'analyse d?terministe."""
        return analyze_dependencies(
            base_files,
            head_files,
            self.registry,
            self.rules,
            changed_files,
        )

    def interpret(
        self,
        result: DependencyAnalysisResult,
    ) -> DependencyAnalysisResult:
        """Exige l'interpr?tation Gemini, m?me sans constat."""
        self._explain(result)
        return result

    def run(
        self,
        base_files: Mapping[str, str],
        head_files: Mapping[str, str],
        changed_files: set[str] | None = None,
    ) -> DependencyAnalysisResult:
        """Conserve le fonctionnement historique de l'agent."""
        result = self.prepare(base_files, head_files, changed_files)
        return self.interpret(result)

    def _explain(self, result: DependencyAnalysisResult) -> None:
        """Enrichit les constats et exige une réponse valide de Gemini."""
        prompt = USER_PROMPT.format(
            findings_json=_findings_payload(
                result.findings,
                self.max_context_chars,
            ),
            summary=result.summary,
        )

        try:
            raw = self.llm.complete(SYSTEM_PROMPT, prompt)
            explanations, overall = _parse_llm_answer(raw)
        except (LLMError, ValueError) as exc:
            logger.exception("Analyse Gemini échouée")
            raise DependencyAgentError(
                f"Analyse Gemini obligatoire échouée : {exc}"
            ) from exc

        known = {finding.id: finding for finding in result.findings}

        for finding_id, explanation in explanations.items():
            if finding_id in known:
                known[finding_id].explanation = explanation

        result.summary = f"{result.summary} Analyse Gemini : {overall}"
