"""Agent Gemini chargé d'interpréter les constats de sécurité."""

import json
from collections.abc import Mapping

from src.agents.security_agent.prompts import SYSTEM_PROMPT, USER_PROMPT
from src.analyzers.security.analysis import SecurityAnalyzer
from src.analyzers.security.comparison import compare_security
from src.analyzers.security.models import SecurityAnalysisResult
from src.services.llm_service import BaseLLM, LLMError

MAX_FIELD_CHARS = 500
MAX_SUMMARY_CHARS = 2000
PROMPT_CONTEXT_RESERVE = 2000
GEMINI_MAX_OUTPUT_TOKENS = 4000


class SecurityAgentError(RuntimeError):
    """Erreur empêchant la validation complète de l'analyse de sécurité."""


def _parse_answer(raw: str) -> dict:
    """Extrait et valide la structure JSON retournée par Gemini."""
    if not isinstance(raw, str) or not raw.strip():
        raise SecurityAgentError("Gemini a retourné une réponse vide.")

    start = raw.find("{")
    end = raw.rfind("}")

    if start == -1 or end <= start:
        raise SecurityAgentError("La réponse Gemini ne contient pas de JSON valide.")

    try:
        data = json.loads(raw[start : end + 1])
    except json.JSONDecodeError as exc:
        raise SecurityAgentError(f"JSON Gemini invalide : {exc}") from exc

    if not isinstance(data, dict):
        raise SecurityAgentError("La réponse Gemini doit être un objet JSON.")

    for field in ("explanations", "recommendations"):
        if not isinstance(data.get(field), dict):
            raise SecurityAgentError(f"Le champ '{field}' doit être un objet JSON.")

        for finding_id, value in data[field].items():
            if not isinstance(finding_id, str) or not isinstance(value, str):
                raise SecurityAgentError(f"Valeur invalide dans le champ '{field}'.")
            if not value.strip():
                raise SecurityAgentError(
                    f"Valeur vide pour le constat {finding_id} dans '{field}'."
                )

    if not isinstance(data.get("overall"), str) or not data["overall"].strip():
        raise SecurityAgentError("Le champ 'overall' est absent ou vide.")

    return data


class SecurityAgent:
    """Interprète les constats Semgrep avec Gemini."""

    def __init__(
        self,
        llm: BaseLLM,
        analyzer: SecurityAnalyzer | None = None,
        max_context_chars: int = 12000,
    ):
        if llm is None:
            raise SecurityAgentError("Un service Gemini est obligatoire pour l'agent de sécurité.")

        if max_context_chars <= PROMPT_CONTEXT_RESERVE:
            raise SecurityAgentError("La taille maximale du contexte est insuffisante.")

        self.llm = llm
        self.analyzer = analyzer or SecurityAnalyzer()
        self.max_context_chars = max_context_chars

    @staticmethod
    def _truncate(value, limit=MAX_FIELD_CHARS) -> str:
        if value is None:
            return ""
        value = str(value)
        if len(value) <= limit:
            return value
        return value[:limit] + " [tronqué]"

    def _finding_to_dict(self, finding) -> dict:
        """Construit un contexte compact à partir d'un constat."""
        return {
            "id": finding.id,
            "status": str(finding.status),
            "severity": str(finding.severity),
            "category": self._truncate(finding.category),
            "title": self._truncate(finding.title),
            "file": self._truncate(finding.file),
            "line": finding.line,
            "description": self._truncate(finding.description),
            "evidence": self._truncate(finding.evidence),
            "tool": self._truncate(finding.tool),
        }

    def _build_batches(self, findings: list) -> list[list]:
        """Découpe les constats selon la limite de contexte."""
        max_chars = self.max_context_chars - PROMPT_CONTEXT_RESERVE
        batches = []
        current_batch = []
        current_size = 2

        for finding in findings:
            item = self._finding_to_dict(finding)
            item_size = len(json.dumps(item, ensure_ascii=False)) + 1

            if item_size > max_chars:
                raise SecurityAgentError(f"Le constat {finding.id} dépasse la limite de contexte.")

            if current_batch and current_size + item_size > max_chars:
                batches.append(current_batch)
                current_batch = []
                current_size = 2

            current_batch.append(finding)
            current_size += item_size

        if current_batch:
            batches.append(current_batch)

        # Même sans constat, Gemini doit être appelé.
        if not batches:
            batches.append([])

        return batches

    @staticmethod
    def _validate_ids(data: dict, expected_ids: set[str]) -> bool:
        """Vérifie la couverture exacte des identifiants."""
        return (
            set(data["explanations"].keys()) == expected_ids
            and set(data["recommendations"].keys()) == expected_ids
        )

    def _call_gemini(
        self,
        batch: list,
        summary: str,
        previous_summaries: list[str],
        batch_role: str,
    ) -> dict:
        findings_json = json.dumps(
            [self._finding_to_dict(item) for item in batch],
            ensure_ascii=False,
            indent=2,
        )

        prompt = USER_PROMPT.format(
            summary=self._truncate(summary, MAX_SUMMARY_CHARS),
            findings_json=findings_json,
            previous_summaries=json.dumps(previous_summaries, ensure_ascii=False),
            batch_role=batch_role,
        )

        try:
            raw = self.llm.complete(
                SYSTEM_PROMPT,
                prompt,
                max_tokens=GEMINI_MAX_OUTPUT_TOKENS,
            )
        except LLMError as exc:
            raise SecurityAgentError(f"Échec de l'interprétation Gemini : {exc}") from exc

        return _parse_answer(raw)

    def _interpret(self, result: SecurityAnalysisResult) -> None:
        """Interprète tous les constats et applique les résultats validés."""
        findings = result.findings

        ids = [finding.id for finding in findings]
        if len(ids) != len(set(ids)):
            raise SecurityAgentError("Des identifiants de constats sont dupliqués.")

        batches = self._build_batches(findings)

        # Vérification du budget avant de commencer les appels.
        available_calls = self.llm.max_calls - self.llm.calls
        if available_calls < len(batches):
            raise SecurityAgentError("Budget Gemini insuffisant pour traiter tous les lots.")

        explanations = {}
        recommendations = {}
        previous_summaries = []

        for index, batch in enumerate(batches):
            is_last = index == len(batches) - 1

            if not batch:
                batch_role = "Dernier et unique lot : aucun constat de sécurité."
            elif is_last:
                batch_role = "Dernier lot : produire la synthèse globale de l'analyse."
            else:
                batch_role = "Lot intermédiaire : produire une observation partielle."

            data = self._call_gemini(
                batch=batch,
                summary=result.summary,
                previous_summaries=previous_summaries,
                batch_role=batch_role,
            )

            expected_ids = {finding.id for finding in batch}

            # Une seule tentative de correction en cas d'identifiants incorrects.
            if not self._validate_ids(data, expected_ids):
                if self.llm.calls >= self.llm.max_calls:
                    raise SecurityAgentError("Identifiants Gemini incorrects et budget épuisé.")

                correction_prompt = (
                    "CORRECTION OBLIGATOIRE : ta réponse précédente ne "
                    "respectait pas exactement les identifiants attendus.\n"
                    f"Identifiants attendus : {sorted(expected_ids)}\n"
                    "Retourne un JSON complet avec explanations et "
                    "recommendations contenant exactement ces identifiants. "
                    "Ne modifie pas les identifiants."
                )

                try:
                    raw = self.llm.complete(
                        SYSTEM_PROMPT,
                        correction_prompt
                        + "\n\nRéponse précédente :\n"
                        + json.dumps(data, ensure_ascii=False),
                        max_tokens=GEMINI_MAX_OUTPUT_TOKENS,
                        conditional=True,
                    )
                except LLMError as exc:
                    raise SecurityAgentError(f"Échec de la correction Gemini : {exc}") from exc

                data = _parse_answer(raw)

                if not self._validate_ids(data, expected_ids):
                    raise SecurityAgentError(
                        f"Couverture des identifiants incorrecte pour le lot {index + 1}."
                    )

            explanations.update(data["explanations"])
            recommendations.update(data["recommendations"])
            previous_summaries.append(data["overall"])

        # Validation finale avant toute modification des constats.
        all_expected_ids = set(ids)

        if set(explanations) != all_expected_ids:
            raise SecurityAgentError("Couverture finale incorrecte des explications.")

        if set(recommendations) != all_expected_ids:
            raise SecurityAgentError("Couverture finale incorrecte des recommandations.")

        # Application uniquement après validation complète de tous les lots.
        for finding in findings:
            finding.explanation = explanations[finding.id]
            finding.recommendation = recommendations[finding.id]

        if previous_summaries:
            result.summary = f"{result.summary}\n\nAnalyse Gemini : {previous_summaries[-1]}"

    def prepare(
        self,
        base_files: Mapping[str, str],
        head_files: Mapping[str, str],
        changed_files: set[str] | None = None,
    ) -> SecurityAnalysisResult:
        """Ex?cute uniquement l'analyse d?terministe de s?curit?."""
        return compare_security(
            base_files=base_files,
            head_files=head_files,
            analyzer=self.analyzer,
            changed_files=changed_files,
        )

    def required_calls(self, result: SecurityAnalysisResult) -> int:
        """Nombre d?appels initiaux n?cessaires, un par lot."""
        batches = self._build_batches(result.findings)
        return len(batches)

    def interpret(self, result: SecurityAnalysisResult) -> SecurityAnalysisResult:
        """Exige l'interpr?tation Gemini compl?te."""
        self._interpret(result)
        return result

    def run(
        self,
        base_files: Mapping[str, str],
        head_files: Mapping[str, str],
        changed_files: set[str] | None = None,
    ) -> SecurityAnalysisResult:
        """Conserve le fonctionnement historique de l'agent."""
        result = self.prepare(base_files, head_files, changed_files)
        return self.interpret(result)
