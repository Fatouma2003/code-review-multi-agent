"""Agent Détecteur-Dette-Technique : analyse BASE/HEAD et interprétation Gemini obligatoire."""

from __future__ import annotations

import json
import logging
import re
import time
from collections import deque
from collections.abc import Mapping
from math import ceil

from src.agents.technical_debt_agent.prompts import SYSTEM_PROMPT, USER_PROMPT
from src.analyzers.quality.analysis import QualityAnalyzer
from src.analyzers.quality.comparison import compare_quality
from src.analyzers.quality.models import QualityAnalysisResult, QualityThresholds
from src.core.schemas import Finding
from src.services.llm_service import BaseLLM, LLMError

logger = logging.getLogger(__name__)

MAX_FIELD_CHARS = 500
MAX_SUMMARY_CHARS = 2000
PROMPT_CONTEXT_RESERVE = 7000
MAX_PREVIOUS_SUMMARY_CHARS = 300

# Marge de sécurité appliquée au comptage avant l'appel Gemini.
TOKEN_SAFETY_MARGIN = 1.05

# Une seule reprise supplémentaire pour toute l'analyse.
TRANSIENT_RETRY_DELAY_SECONDS = 2


class TechnicalDebtAgentError(RuntimeError):
    """Erreur empêchant la validation de l'analyse de dette technique."""


def _is_transient_gemini_error(exc: LLMError) -> bool:
    """Identifie uniquement les erreurs temporaires Gemini 503 et 504."""

    current: BaseException | None = exc
    visited: set[int] = set()

    while current is not None and id(current) not in visited:
        visited.add(id(current))

        status_code = getattr(current, "status_code", None)

        if str(status_code) in {"503", "504"}:
            return True

        message = str(current).upper()

        if re.search(r"(?<!\d)(503|504)(?!\d)", message):
            return True

        if "UNAVAILABLE" in message or "DEADLINE_EXCEEDED" in message:
            return True

        current = current.__cause__ or current.__context__

    return False


def _finding_to_dict(finding: Finding) -> dict:
    """Convertit un constat en données compactes destinées à Gemini."""

    if not isinstance(finding.id, str) or not finding.id.strip():
        raise TechnicalDebtAgentError("Un constat possède un identifiant vide ou invalide.")

    if len(finding.id) > 100:
        raise TechnicalDebtAgentError(
            f"L'identifiant du constat dépasse 100 caractères : {finding.id[:30]}..."
        )

    if not isinstance(finding.file, str) or not finding.file.strip():
        raise TechnicalDebtAgentError(f"Le chemin du fichier du constat {finding.id} est invalide.")

    if len(finding.file) > MAX_FIELD_CHARS:
        raise TechnicalDebtAgentError(
            f"Le chemin du fichier du constat {finding.id} dépasse {MAX_FIELD_CHARS} caractères."
        )

    return {
        "id": finding.id,
        "status": finding.status.value,
        "severity": finding.severity.value,
        "category": finding.category,
        "title": finding.title[:MAX_FIELD_CHARS],
        "file": finding.file,
        "description": finding.description[:MAX_FIELD_CHARS],
        "evidence": finding.evidence[:MAX_FIELD_CHARS],
        "recommendation": finding.recommendation[:MAX_FIELD_CHARS],
    }


def _payload(findings: list[Finding], max_chars: int) -> str:
    """Sérialise les constats sans en supprimer silencieusement."""

    payload = [_finding_to_dict(finding) for finding in findings]
    serialized = json.dumps(payload, ensure_ascii=False)

    if len(serialized) > max_chars:
        raise TechnicalDebtAgentError(
            "Un lot de constats dépasse la limite de préparation en caractères."
        )

    return serialized


def _build_batches(
    findings: list[Finding],
    max_chars: int,
) -> list[list[Finding]]:
    """Construit des lots initiaux selon une limite de caractères."""

    if not findings:
        return [[]]

    batches: list[list[Finding]] = []
    current_batch: list[Finding] = []

    for finding in findings:
        candidate = current_batch + [finding]

        serialized = json.dumps(
            [_finding_to_dict(item) for item in candidate],
            ensure_ascii=False,
        )

        if len(serialized) <= max_chars:
            current_batch = candidate
            continue

        if not current_batch:
            raise TechnicalDebtAgentError(
                f"Le constat {finding.id} dépasse à lui seul "
                "la limite de préparation en caractères."
            )

        batches.append(current_batch)
        current_batch = [finding]

        single_serialized = json.dumps(
            [_finding_to_dict(finding)],
            ensure_ascii=False,
        )

        if len(single_serialized) > max_chars:
            raise TechnicalDebtAgentError(
                f"Le constat {finding.id} dépasse à lui seul "
                "la limite de préparation en caractères."
            )

    if current_batch:
        batches.append(current_batch)

    return batches


def _parse_answer(raw: str) -> tuple[dict[str, str], str]:
    """Valide strictement la réponse JSON complète de Gemini."""

    if not isinstance(raw, str):
        raise ValueError("La réponse Gemini doit être une chaîne de caractères.")

    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Réponse Gemini : JSON invalide ou texte parasite : {exc}") from exc

    if not isinstance(data, dict):
        raise ValueError("La réponse Gemini doit être un objet JSON.")

    if set(data) != {"explanations", "overall"}:
        raise ValueError(
            "La réponse Gemini doit contenir exactement les champs explanations et overall."
        )

    explanations = data["explanations"]

    if not isinstance(explanations, dict):
        raise ValueError("explanations doit être un objet JSON.")

    for key, value in explanations.items():
        if not isinstance(key, str) or not key.strip():
            raise ValueError("Chaque identifiant de constat doit être une chaîne non vide.")

        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"Explication vide ou invalide pour le constat {key}.")

    overall = data["overall"]

    if not isinstance(overall, str) or not overall.strip():
        raise ValueError("overall doit contenir une synthèse non vide.")

    return explanations, overall.strip()


class TechnicalDebtAgent:
    """Coordonne l'analyse déterministe et exige une interprétation Gemini valide."""

    def __init__(
        self,
        llm: BaseLLM,
        analyzer: QualityAnalyzer | None = None,
        thresholds: QualityThresholds | None = None,
        max_context_chars: int | None = None,
    ) -> None:
        if llm is None:
            raise ValueError("Une instance LLM est obligatoire pour TechnicalDebtAgent.")

        configured_chars = (
            max_context_chars if max_context_chars is not None else llm.max_context_chars
        )

        if configured_chars <= 2000:
            raise ValueError("max_context_chars doit être supérieur à 2000.")

        if llm.max_input_tokens <= 0:
            raise ValueError("La limite maximale de tokens en entrée doit être positive.")

        if llm.max_output_tokens <= 0:
            raise ValueError("La limite maximale de tokens en sortie doit être positive.")

        self.llm = llm
        self.analyzer = analyzer or QualityAnalyzer(thresholds=thresholds)
        self.max_context_chars = configured_chars

    def prepare(
        self,
        base_files: Mapping[str, str],
        head_files: Mapping[str, str],
        changed_files: set[str] | None = None,
    ) -> QualityAnalysisResult:
        """Ex?cute uniquement la comparaison d?terministe BASE/HEAD."""
        return compare_quality(
            base_files,
            head_files,
            self.analyzer,
            changed_files,
        )

    def plan_interpretation(
        self,
        result: QualityAnalysisResult,
    ) -> list[list[Finding]]:
        """Pr?pare et valide les lots sans effectuer d'appel Gemini."""
        effective_reserve = min(
            PROMPT_CONTEXT_RESERVE,
            self.max_context_chars - 1000,
        )
        available_chars = self.max_context_chars - effective_reserve

        batches = _build_batches(
            result.findings,
            available_chars,
        )

        return self._plan_batches(
            result,
            batches,
            available_chars,
            check_budget=False,
        )

    @staticmethod
    def required_calls(planned_batches: list[list[Finding]]) -> int:
        """Nombre d?appels initiaux n?cessaires, un par lot."""
        return len(planned_batches)

    def interpret(
        self,
        result: QualityAnalysisResult,
        planned_batches: list[list[Finding]] | None = None,
    ) -> QualityAnalysisResult:
        """Exige l'interpr?tation Gemini compl?te."""
        self._explain(result, planned_batches=planned_batches)
        return result

    def run(
        self,
        base_files: Mapping[str, str],
        head_files: Mapping[str, str],
        changed_files: set[str] | None = None,
    ) -> QualityAnalysisResult:
        """Conserve le fonctionnement historique de l'agent."""
        result = self.prepare(base_files, head_files, changed_files)
        planned_batches = self.plan_interpretation(result)
        return self.interpret(result, planned_batches=planned_batches)

    def _count_prompt_tokens(self, prompt: str) -> int:
        """Compte les tokens du prompt complet, avec marge de sécurité."""

        token_count = self.llm.count_tokens(
            SYSTEM_PROMPT,
            prompt,
        )

        if not isinstance(token_count, int) or token_count <= 0:
            raise TechnicalDebtAgentError("Le compteur de tokens a retourné une valeur invalide.")

        safe_count = ceil(token_count * TOKEN_SAFETY_MARGIN)

        return safe_count

    def _check_prompt_size(self, prompt: str) -> int:
        """Vérifie que le prompt complet respecte la limite configurée."""

        token_count = self._count_prompt_tokens(prompt)

        if token_count > self.llm.max_input_tokens:
            raise TechnicalDebtAgentError(
                "Prompt trop volumineux : "
                f"{token_count} tokens estimés avec marge de sécurité, "
                f"limite configurée : {self.llm.max_input_tokens}."
            )

        return token_count

    def _plan_batches(
        self,
        result: QualityAnalysisResult,
        batches: list[list[Finding]],
        available_chars: int,
        check_budget: bool = True,
    ) -> list[list[Finding]]:
        """Prépare les lots et vérifie le budget avant toute génération Gemini."""

        planned_batches = list(batches)

        while True:
            split_index = None

            for index, batch in enumerate(planned_batches):
                # Réserver une place prudente pour les résumés précédents.
                # Chaque résumé réel est limité à MAX_PREVIOUS_SUMMARY_CHARS.
                previous_summaries_text = (
                    "\n".join(
                        f"- Lot {previous_index}: {'X' * MAX_PREVIOUS_SUMMARY_CHARS}"
                        for previous_index in range(1, index + 1)
                    )
                    if index > 0
                    else "Aucune observation précédente."
                )

                is_last_batch = index == len(planned_batches) - 1

                batch_role = (
                    "DERNIER LOT : produire la synthèse globale de toute l'analyse."
                    if is_last_batch
                    else (
                        "LOT INTERMÉDIAIRE : produire une observation provisoire "
                        "portant uniquement sur les constats du lot actuel."
                    )
                )

                findings_json = _payload(
                    batch,
                    available_chars,
                )

                prompt = USER_PROMPT.format(
                    findings_json=findings_json,
                    summary=result.summary[:MAX_SUMMARY_CHARS],
                    previous_summaries=previous_summaries_text,
                    batch_role=batch_role,
                )

                # Compter le prompt complet avant toute génération.
                prompt_tokens = self._count_prompt_tokens(prompt)

                if prompt_tokens <= self.llm.max_input_tokens:
                    continue

                if len(batch) <= 1:
                    finding_id = batch[0].id if batch else "aucun constat"

                    raise TechnicalDebtAgentError(
                        "Le prompt dépasse la limite de tokens même "
                        "avec un seul constat ou sans constat. "
                        f"Élément concerné : {finding_id}."
                    )

                split_index = index
                break

            # Tous les lots respectent la limite de tokens.
            if split_index is None:
                break

            # Subdivision du premier lot trop volumineux.
            batch = planned_batches.pop(split_index)
            middle = len(batch) // 2

            left_batch = batch[:middle]
            right_batch = batch[middle:]

            planned_batches[split_index:split_index] = [
                left_batch,
                right_batch,
            ]

            logger.info(
                "Planification : lot subdivisé avant génération Gemini : "
                "%s constat(s) -> %s et %s.",
                len(batch),
                len(left_batch),
                len(right_batch),
            )

        # Vérifier le budget après toutes les subdivisions.
        if check_budget:
            remaining_calls = self.llm.max_calls - self.llm.calls

            if len(planned_batches) > remaining_calls:
                raise TechnicalDebtAgentError(
                    "Budget Gemini insuffisant apr?s planification : "
                    f"{len(planned_batches)} g?n?ration(s) n?cessaire(s), "
                    f"{remaining_calls} appel(s) disponible(s)."
                )

            logger.info(
                "Planification termin?e : %s lot(s), "
                "budget disponible : %s appel(s).",
                len(planned_batches),
                remaining_calls,
            )

        return planned_batches

    def _explain(
        self,
        result: QualityAnalysisResult,
        planned_batches: list[list[Finding]] | None = None,
    ) -> None:
        """Explique tous les constats par lots et produit une synthèse globale."""

        known = {finding.id: finding for finding in result.findings}

        if len(known) != len(result.findings):
            raise TechnicalDebtAgentError("Des identifiants de constats sont dupliqués.")

        # Conserver le calcul n?cessaire ? la construction des payloads.
        effective_reserve = min(
            PROMPT_CONTEXT_RESERVE,
            self.max_context_chars - 1000,
        )
        available_chars = self.max_context_chars - effective_reserve

        # Le workflow transmet les lots pr?valid?s ; le mode standalone
        # conserve la planification et le garde-fou budg?taire local.
        if planned_batches is None:
            batches = _build_batches(
                result.findings,
                available_chars,
            )
            planned_batches = self._plan_batches(
                result,
                batches,
                available_chars,
            )

        # Phase 2 : ex?cution des lots d?j? valid?s.
        pending_batches = deque(planned_batches)

        all_explanations: dict[str, str] = {}
        previous_summaries: list[str] = []
        final_summary: str | None = None

        # Une seule reprise temporaire est autorisée pour toute l'analyse.
        transient_retry_used = False

        def complete_with_retry(
            prompt: str,
            *,
            conditional: bool = False,
        ) -> str:
            """Appelle Gemini avec une reprise unique pour les erreurs 503/504."""

            nonlocal transient_retry_used

            try:
                return self.llm.complete(
                    SYSTEM_PROMPT,
                    prompt,
                    max_tokens=self.llm.max_output_tokens,
                    conditional=conditional,
                )

            except LLMError as exc:
                # Ne jamais réessayer les quotas, erreurs d'authentification,
                # erreurs de configuration ou autres erreurs permanentes.
                if not _is_transient_gemini_error(exc):
                    raise

                if transient_retry_used:
                    raise

                if self.llm.calls >= self.llm.max_calls:
                    raise

                transient_retry_used = True

                logger.warning(
                    "Erreur Gemini temporaire détectée. "
                    "Nouvelle tentative unique dans %s seconde(s).",
                    TRANSIENT_RETRY_DELAY_SECONDS,
                )

                time.sleep(TRANSIENT_RETRY_DELAY_SECONDS)

                return self.llm.complete(
                    SYSTEM_PROMPT,
                    prompt,
                    max_tokens=self.llm.max_output_tokens,
                    conditional=True,
                )

        batch_index = 0

        while pending_batches:
            batch = pending_batches.popleft()

            batch_index += 1

            # La synthèse globale est demandée uniquement dans le dernier lot.
            is_last_batch = not pending_batches

            batch_role = (
                "DERNIER LOT : produire la synthèse globale de toute l'analyse."
                if is_last_batch
                else (
                    "LOT INTERMÉDIAIRE : produire une observation provisoire "
                    "portant uniquement sur les constats du lot actuel."
                )
            )

            previous_summaries_text = (
                "\n".join(
                    f"- Lot {index}: {summary}"
                    for index, summary in enumerate(
                        previous_summaries,
                        start=1,
                    )
                )
                if previous_summaries
                else "Aucune observation précédente."
            )

            try:
                findings_json = _payload(
                    batch,
                    available_chars,
                )

                prompt = USER_PROMPT.format(
                    findings_json=findings_json,
                    summary=result.summary[:MAX_SUMMARY_CHARS],
                    previous_summaries=previous_summaries_text,
                    batch_role=batch_role,
                )

                logger.info(
                    "Envoi du lot %s : %s constat(s), prompt validé pendant la planification.",
                    batch_index,
                    len(batch),
                )

                # Première demande Gemini avec reprise temporaire éventuelle.
                raw = complete_with_retry(prompt)

                explanations, overall = _parse_answer(raw)

                batch_ids = {finding.id for finding in batch}

                returned_ids = set(explanations)
                unknown_ids = returned_ids - batch_ids
                missing_ids = batch_ids - returned_ids

                # Une seule demande corrective est autorisée.
                if unknown_ids or missing_ids:
                    if self.llm.calls >= self.llm.max_calls:
                        raise ValueError("Réponse Gemini incorrecte et budget d'appels épuisé.")

                    expected_ids = json.dumps(
                        sorted(batch_ids),
                        ensure_ascii=False,
                    )

                    correction_prompt = (
                        prompt + "\n\nCORRECTION OBLIGATOIRE DE TA REPONSE "
                        "PRECEDENTE :\n"
                        + "Liste exacte des identifiants autorisés : "
                        + f"{expected_ids}\n"
                        + "Retourne exactement une explication non vide "
                        "pour chaque identifiant de cette liste.\n"
                        + "N'ajoute aucun autre identifiant.\n"
                        + "Ne modifie pas les identifiants.\n"
                        + "Respecte exactement le format JSON demandé, "
                        "avec les champs explanations et overall."
                    )

                    # Le prompt correctif est lui aussi contrôlé.
                    self._check_prompt_size(correction_prompt)

                    logger.warning(
                        "Réponse Gemini incorrecte pour le lot %s. Demande corrective.",
                        batch_index,
                    )

                    raw = complete_with_retry(
                        correction_prompt,
                        conditional=True,
                    )

                    explanations, overall = _parse_answer(raw)

                    returned_ids = set(explanations)
                    unknown_ids = returned_ids - batch_ids
                    missing_ids = batch_ids - returned_ids

                # Validation stricte après la demande corrective.
                if unknown_ids:
                    raise ValueError(
                        "Gemini a retourné des identifiants inconnus : "
                        + ", ".join(sorted(unknown_ids))
                    )

                if missing_ids:
                    raise ValueError(
                        "Gemini n'a pas expliqué tous les constats du lot : "
                        + ", ".join(sorted(missing_ids))
                    )

                all_explanations.update(explanations)

                if is_last_batch:
                    final_summary = overall
                else:
                    previous_summaries.append(overall[:MAX_PREVIOUS_SUMMARY_CHARS])

                logger.info(
                    "Lot Gemini validé : %s constat(s) expliqué(s).",
                    len(batch),
                )

            except TechnicalDebtAgentError:
                raise

            except (LLMError, ValueError) as exc:
                logger.exception(
                    "Interprétation Gemini échouée pour le lot %s.",
                    batch_index,
                )

                raise TechnicalDebtAgentError(
                    f"Analyse Gemini obligatoire échouée (lot {batch_index}) : {exc}"
                ) from exc

        # Vérification finale de la couverture de tous les constats.
        missing_final = set(known) - set(all_explanations)

        if missing_final:
            raise TechnicalDebtAgentError(
                "Analyse Gemini incomplète. Constats sans explication : "
                + ", ".join(sorted(missing_final))
            )

        if not final_summary or not final_summary.strip():
            raise TechnicalDebtAgentError("Analyse Gemini incomplète : synthèse globale absente.")

        # Affectation uniquement après validation complète.
        for finding_id, explanation in all_explanations.items():
            known[finding_id].explanation = explanation

        result.summary = f"{result.summary} Analyse Gemini : {final_summary}"
