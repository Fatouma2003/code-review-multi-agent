
"""Agent Analyste-Dépendances : analyse déterministe et interprétation obligatoire par LLM."""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping
from math import ceil

from src.agents.dependency_agent.prompts import SYSTEM_PROMPT, USER_PROMPT
from src.analyzers.dependency.analysis import analyze_dependencies
from src.analyzers.dependency.models import DependencyAnalysisResult, DependencyRules
from src.core.schemas import Finding
from src.language_engine.registry import AdapterRegistry, build_default_registry
from src.services.llm_service import BaseLLM, LLMError

logger = logging.getLogger(__name__)

MAX_FIELD_CHARS = 400
PROMPT_SAFETY_MARGIN = 1.10
PROMPT_CONTEXT_RESERVE_CHARS = 2500


class DependencyAgentError(RuntimeError):
    """Erreur empêchant la validation de l'analyse des dépendances."""


def _clip(text: str | None) -> str:
    return (text or "")[:MAX_FIELD_CHARS]


def _finding_dict(finding: Finding) -> dict[str, object]:
    return {
        "id": finding.id,
        "severity": finding.severity.value,
        "status": finding.status.value,
        "category": finding.category,
        "title": finding.title[:MAX_FIELD_CHARS],
        "file": finding.file,
        "description": _clip(finding.description),
        "evidence": _clip(finding.evidence),
    }


def _findings_payload(findings: list[Finding], max_chars: int) -> str:
    """Construit un JSON compact des constats, sans transmettre le code source."""
    payload: list[dict[str, object]] = []

    for finding in findings:
        if finding is None:
            continue
        payload.append(_finding_dict(finding))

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
        """Exécute uniquement l'analyse déterministe."""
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
        planned_batches: list[list[Finding]] | None = None,
    ) -> DependencyAnalysisResult:
        """Interprète les constats par lots ; aucun appel LLM s'il n'y a aucun constat."""
        self._explain(result, planned_batches=planned_batches)
        return result

    def plan_interpretation(
        self, result: DependencyAnalysisResult
    ) -> list[list[Finding]]:
        """Prépare les lots localement, sans appel réseau ni LLM."""
        if not result.findings:
            return []
        return self._split_batches(result.findings, result.summary)

    @staticmethod
    def required_calls(result: DependencyAnalysisResult) -> int:
        """Nombre d'appels nécessaires (0 sans constat)."""
        return 1 if result.findings else 0

    def _split_batches(self, findings: list[Finding], summary: str = "") -> list[list[Finding]]:
        max_payload_chars = max(500, self.max_context_chars - PROMPT_CONTEXT_RESERVE_CHARS)
        batches: list[list[Finding]] = []
        current: list[Finding] = []

        def payload_size(items: list[Finding]) -> int:
            return len(json.dumps([_finding_dict(item) for item in items], ensure_ascii=False))

        for finding in findings:
            candidate = current + [finding]
            if current and payload_size(candidate) > max_payload_chars:
                batches.append(current)
                current = [finding]
            else:
                current = candidate

        if current:
            batches.append(current)

        # Découpage adaptatif selon les tokens estimés localement.
        planned: list[list[Finding]] = []
        for batch in batches:
            planned.extend(self._split_by_tokens(result_summary=summary, batch=batch))
        return planned

    def _prompt_for(self, batch: list[Finding], summary: str, max_chars: int | None = None) -> str:
        findings_json = _findings_payload(batch, max_chars or (self.max_context_chars - 3000))
        return USER_PROMPT.format(findings_json=findings_json, summary=summary)

    def _split_by_tokens(
        self, *, result_summary: str, batch: list[Finding]
    ) -> list[list[Finding]]:
        """Découpe un lot tant que le prompt estimé dépasse la limite configurée."""
        if not batch:
            return [batch]
        pending = [batch]
        ready: list[list[Finding]] = []
        guard = 0
        limit = max(1, len(batch) * 3 + 5)
        while pending:
            guard += 1
            if guard > limit:
                raise DependencyAgentError("Subdivision de lot anormale : arrêt de sécurité.")
            current = pending.pop(0)
            try:
                safe = ceil(
                    self.llm.count_tokens(SYSTEM_PROMPT, self._prompt_for(current, result_summary))
                    * PROMPT_SAFETY_MARGIN
                )
            except Exception:
                fallback_prompt = self._prompt_for(current, result_summary)
                safe = ceil(len(fallback_prompt) / 3 * PROMPT_SAFETY_MARGIN)
            if safe <= self.llm.max_input_tokens:
                ready.append(current)
                continue
            if len(current) <= 1:
                raise DependencyAgentError(
                    "Le prompt dépasse la limite de tokens même avec un seul constat "
                    f"({current[0].id})."
                )
            middle = len(current) // 2
            pending.insert(0, current[middle:])
            pending.insert(0, current[:middle])
        return ready

    def run(
        self,
        base_files: Mapping[str, str],
        head_files: Mapping[str, str],
        changed_files: set[str] | None = None,
    ) -> DependencyAnalysisResult:
        """Conserve le fonctionnement historique de l'agent."""
        result = self.prepare(base_files, head_files, changed_files)
        return self.interpret(result)

    def _explain(
        self,
        result: DependencyAnalysisResult,
        planned_batches: list[list[Finding]] | None = None,
    ) -> None:
        """Enrichit les constats ; validation stricte des identifiants et relance corrective."""
        if not result.findings:
            note = "Aucun constat de dépendance à interpréter : aucun appel LLM effectué."
            if note not in result.summary:
                result.summary = f"{result.summary} {note}".strip()
            return

        batches = (
            planned_batches
            if planned_batches is not None
            else self._split_batches(result.findings, result.summary)
        )
        known = {finding.id: finding for finding in result.findings}
        overall_parts: list[str] = []

        for index, batch in enumerate(batches):
            prompt = self._prompt_for(batch, result.summary)
            expected = {finding.id for finding in batch}
            explanations, overall = self._call_and_validate(prompt, expected, index)
            for finding_id, explanation in explanations.items():
                known[finding_id].explanation = explanation
            overall_parts.append(overall)

        if overall_parts:
            result.summary = f"{result.summary} Analyse Gemini : {overall_parts[-1]}".strip()

    def _call_and_validate(
        self, prompt: str, expected: set[str], batch_index: int
    ) -> tuple[dict[str, str], str]:
        def _complete(
            current_prompt: str, *, conditional: bool = False
        ) -> tuple[dict[str, str], str]:
            try:
                if hasattr(self.llm, "ensure_prompt_fits"):
                    self.llm.ensure_prompt_fits(SYSTEM_PROMPT, current_prompt)
                raw = self.llm.complete(SYSTEM_PROMPT, current_prompt, conditional=conditional)
                return _parse_llm_answer(raw)
            except LLMError as exc:
                logger.error(
                    "Interprétation Gemini des dépendances échouée (lot %s, type=%s).",
                    batch_index + 1,
                    type(exc).__name__,
                )
                raise DependencyAgentError(
                    f"Analyse Gemini obligatoire échouée (lot {batch_index + 1}) : {exc}"
                ) from exc
            except ValueError as exc:
                raise DependencyAgentError(
                    f"Réponse Gemini invalide pour le lot {batch_index + 1} : {exc}"
                ) from exc

        explanations, overall = _complete(prompt)
        unknown = set(explanations) - expected
        missing = expected - set(explanations)

        if unknown or missing:
            if getattr(self.llm, "calls", 0) >= getattr(self.llm, "max_calls", 10**9):
                raise DependencyAgentError(
                    "Identifiants Gemini incorrects et budget d'appels épuisé."
                )
            details = []
            if unknown:
                details.append("identifiants inconnus : " + ", ".join(sorted(unknown)))
            if missing:
                details.append("identifiants manquants : " + ", ".join(sorted(missing)))
            corrective = (
                prompt
                + "\n\nCORRECTION OBLIGATOIRE : "
                + "; ".join(details)
                + ". Retourne exactement une explication pour les identifiants autorisés : "
                + json.dumps(sorted(expected), ensure_ascii=False)
                + ". N'ajoute aucun identifiant."
            )
            explanations, overall = _complete(corrective, conditional=True)
            unknown = set(explanations) - expected
            missing = expected - set(explanations)
            if unknown or missing:
                raise DependencyAgentError(
                    "Couverture des identifiants incorrecte après correction "
                    f"(inconnus={sorted(unknown)}, manquants={sorted(missing)})."
                )

        return explanations, overall
