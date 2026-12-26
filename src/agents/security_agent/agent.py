"""Agent Gemini chargé d'interpréter les constats de sécurité."""

import json
from collections.abc import Mapping
from math import ceil

from src.agents.security_agent.prompts import SYSTEM_PROMPT, USER_PROMPT
from src.analyzers.security.analysis import DEFAULT_RECOMMENDATION, SecurityAnalyzer
from src.analyzers.security.comparison import compare_security
from src.analyzers.security.models import SecurityAnalysisResult
from src.core.redaction import mask_secrets
from src.core.schemas import RegressionStatus
from src.services.llm_service import BaseLLM, LLMError

MAX_FIELD_CHARS = 500
MAX_SUMMARY_CHARS = 2000
PROMPT_CONTEXT_RESERVE = 2000
# Limite de sortie par défaut si le LLM n'en expose pas ; sinon llm.max_output_tokens s'applique.
GEMINI_MAX_OUTPUT_TOKENS = 4000
# Chaque constat demande une explication ET une recommandation : un lot trop grand tronquerait
# la réponse JSON. Ce plafond borne la taille de sortie attendue par appel.
MAX_FINDINGS_PER_BATCH = 12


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
        explain_existing: bool = False,
    ):
        if llm is None:
            raise SecurityAgentError("Un service Gemini est obligatoire pour l'agent de sécurité.")

        if max_context_chars <= PROMPT_CONTEXT_RESERVE:
            raise SecurityAgentError("La taille maximale du contexte est insuffisante.")

        self.llm = llm
        self.analyzer = analyzer or SecurityAnalyzer()
        self.max_context_chars = max_context_chars
        # Par défaut, les constats préexistants (EXISTING) ne sont pas envoyés au LLM : ils ne
        # sont pas introduits par la PR et consommeraient le budget d'appels pour rien.
        self.explain_existing = explain_existing

    @property
    def _output_limit(self) -> int:
        limit = getattr(self.llm, "max_output_tokens", None)
        return limit if isinstance(limit, int) and limit > 0 else GEMINI_MAX_OUTPUT_TOKENS

    def _interpretable(self, findings: list) -> list:
        """Constats transmis au LLM (tous, ou seulement ceux qui ne sont pas préexistants)."""
        if self.explain_existing:
            return list(findings)
        return [item for item in findings if item.status != RegressionStatus.EXISTING]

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
            "title": self._truncate(mask_secrets(finding.title)),
            "file": self._truncate(finding.file),
            "line": finding.line,
            "description": self._truncate(mask_secrets(finding.description)),
            "evidence": self._truncate(mask_secrets(finding.evidence)),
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

            if current_batch and (
                current_size + item_size > max_chars or len(current_batch) >= MAX_FINDINGS_PER_BATCH
            ):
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

    def _prompt_for(
        self, batch: list, summary: str, previous_summaries: list[str], batch_role: str
    ) -> str:
        findings_json = json.dumps(
            [self._finding_to_dict(item) for item in batch],
            ensure_ascii=False,
            indent=2,
        )
        return USER_PROMPT.format(
            summary=self._truncate(mask_secrets(summary), MAX_SUMMARY_CHARS),
            findings_json=findings_json,
            previous_summaries=json.dumps(previous_summaries, ensure_ascii=False),
            batch_role=batch_role,
        )

    def _call_gemini(
        self,
        batch: list,
        summary: str,
        previous_summaries: list[str],
        batch_role: str,
    ) -> dict:
        prompt = self._prompt_for(batch, summary, previous_summaries, batch_role)
        try:
            if hasattr(self.llm, "ensure_prompt_fits"):
                self.llm.ensure_prompt_fits(SYSTEM_PROMPT, prompt)
            raw = self.llm.complete(
                SYSTEM_PROMPT,
                prompt,
                max_tokens=self._output_limit,
            )
        except LLMError as exc:
            raise SecurityAgentError(f"Échec de l'interprétation Gemini : {exc}") from exc

        return _parse_answer(raw)

    def _interpret(
        self,
        result: SecurityAnalysisResult,
        planned_batches: list[list] | None = None,
    ) -> None:
        """Interprète tous les constats et applique les résultats validés."""
        findings = result.findings

        ids = [finding.id for finding in findings]
        if len(ids) != len(set(ids)):
            raise SecurityAgentError("Des identifiants de constats sont dupliqués.")

        targets = self._interpretable(findings)
        skipped_existing = len(findings) - len(targets)
        batches = planned_batches if planned_batches is not None else self._build_batches(targets)

        # Vérification du budget avant de commencer les appels.
        available_calls = self.llm.max_calls - self.llm.calls
        if available_calls < len(batches):
            raise SecurityAgentError("Budget Gemini insuffisant pour traiter tous les lots.")

        explanations = {}
        recommendations = {}
        previous_summaries = []

        for index, batch in enumerate(batches):
            is_last = index == len(batches) - 1

            if not batch and skipped_existing:
                batch_role = (
                    "Dernier et unique lot : aucun constat nouveau, modifié ou corrigé à "
                    f"interpréter ; {skipped_existing} constat(s) préexistant(s) ne sont pas "
                    "transmis (voir le résumé déterministe). N'affirme pas qu'aucune alerte "
                    "n'existe."
                )
            elif not batch:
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
                        max_tokens=self._output_limit,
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
        all_expected_ids = {finding.id for finding in targets}

        if set(explanations) != all_expected_ids:
            raise SecurityAgentError("Couverture finale incorrecte des explications.")

        if set(recommendations) != all_expected_ids:
            raise SecurityAgentError("Couverture finale incorrecte des recommandations.")

        # Application uniquement après validation complète de tous les lots.
        for finding in targets:
            finding.explanation = explanations[finding.id]
            suggested = recommendations[finding.id]
            if finding.recommendation and finding.recommendation != DEFAULT_RECOMMENDATION:
                # Correctif fourni par la règle Semgrep : on le conserve (donnée déterministe) et
                # on ajoute la recommandation contextuelle du LLM à l'explication.
                finding.explanation = f"{finding.explanation}\n\nRecommandation contextuelle : {suggested}"  # noqa: E501
            else:
                finding.recommendation = suggested

        if skipped_existing:
            result.summary = (
                f"{result.summary} {skipped_existing} constat(s) préexistant(s) non transmis "
                "au LLM."
            )

        if previous_summaries:
            result.summary = f"{result.summary}\n\nAnalyse Gemini : {previous_summaries[-1]}"

    def prepare(
        self,
        base_files: Mapping[str, str],
        head_files: Mapping[str, str],
        changed_files: set[str] | None = None,
    ) -> SecurityAnalysisResult:
        """Exécute uniquement l'analyse déterministe de sécurité."""
        return compare_security(
            base_files=base_files,
            head_files=head_files,
            analyzer=self.analyzer,
            changed_files=changed_files,
        )

    def plan_interpretation(self, result: SecurityAnalysisResult) -> list[list]:
        """Prépare les lots localement, sans appel réseau ni exception de budget."""
        batches = self._build_batches(self._interpretable(result.findings))
        return self._split_for_tokens(batches, result.summary)

    def required_calls(self, result_or_batches) -> int:
        """Nombre d'appels initiaux nécessaires, sans appel réseau."""
        if isinstance(result_or_batches, (list, tuple)):
            return len(result_or_batches)
        return len(self.plan_interpretation(result_or_batches))

    def _split_for_tokens(self, batches: list[list], summary: str) -> list[list]:
        """Découpage adaptatif selon la limite estimée de tokens d'entrée."""
        if not batches:
            return [[]]
        limit = getattr(self.llm, "max_input_tokens", None)
        if not isinstance(limit, int) or limit <= 0:
            return batches
        pending = list(batches)
        ready: list[list] = []
        guard = 0
        max_guard = sum(len(b) for b in batches) * 3 + max(4, len(batches) * 2)
        while pending:
            guard += 1
            if guard > max_guard:
                raise SecurityAgentError("Subdivision des lots anormale : arrêt de sécurité.")
            batch = pending.pop(0)
            prompt = self._prompt_for(batch, summary, [], "Lot de contrôle de taille.")
            if hasattr(self.llm, "count_tokens"):
                estimated = self.llm.count_tokens(SYSTEM_PROMPT, prompt)
            else:
                estimated = ceil(len(prompt) / 3)
            safe = ceil(estimated * 1.10)
            if safe <= limit:
                ready.append(batch)
                continue
            if len(batch) <= 1:
                finding = batch[0].id if batch else "aucun constat"
                raise SecurityAgentError(
                    "Le prompt dépasse la limite de tokens même avec un seul constat "
                    f"({finding})."
                )
            middle = len(batch) // 2
            pending.insert(0, batch[middle:])
            pending.insert(0, batch[:middle])
        return ready

    def interpret(
        self, result: SecurityAnalysisResult, planned_batches: list[list] | None = None
    ) -> SecurityAnalysisResult:
        """Exige l'interprétation Gemini complète."""
        self._interpret(result, planned_batches=planned_batches)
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
