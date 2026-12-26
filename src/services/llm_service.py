"""Abstraction du fournisseur LLM : les agents ne dépendent d'aucun fournisseur précis.

Le fournisseur Gemini est implémenté via le SDK Google Gen AI.
Les agents utilisent uniquement l'interface commune BaseLLM.
"""

from __future__ import annotations

import logging
import threading
from abc import ABC, abstractmethod
from math import ceil

from config.settings import Settings

logger = logging.getLogger(__name__)

# Marge appliquée aux estimations locales avant de comparer à la limite d'entrée.
PROMPT_SAFETY_MARGIN = 1.10
ALLOWED_THINKING_LEVELS = {"", "off", "none", "disabled", "minimal", "low", "medium", "high"}


class LLMError(RuntimeError):
    """Erreur d'appel au LLM (clé absente, limite atteinte, erreur API...)."""


class BaseLLM(ABC):
    """Interface commune aux fournisseurs LLM, avec budget et limites de contexte."""

    def __init__(
        self,
        max_calls: int,
        max_input_tokens: int = 12000,
        max_output_tokens: int = 6000,
        max_context_chars: int = 12000,
    ) -> None:
        if max_calls <= 0:
            raise ValueError("max_calls doit être strictement positif.")

        if max_input_tokens <= 0:
            raise ValueError("max_input_tokens doit être strictement positif.")

        if max_output_tokens <= 0:
            raise ValueError("max_output_tokens doit être strictement positif.")

        if max_context_chars <= 0:
            raise ValueError("max_context_chars doit être strictement positif.")

        self._lock = threading.RLock()
        self.max_calls = max_calls
        # Sémantique du budget : `calls` compte toute tentative d'appel fournisseur (succès ou
        # échec) ; `failed_calls` distingue les échecs ; `reserved_calls` est le nombre d'appels
        # initiaux encore réservés (décrémenté avant chaque appel initial, jamais restauré).
        self.calls = 0
        self.failed_calls = 0
        self.reserved_calls = 0
        self._reservation_active = False

        self.max_input_tokens = max_input_tokens
        self.max_output_tokens = max_output_tokens
        self.max_context_chars = max_context_chars

    def reserve_initial_calls(self, count: int) -> None:
        """Réserve atomiquement le budget nécessaire aux appels initiaux des agents."""

        if not isinstance(count, int) or isinstance(count, bool) or count < 0:
            raise LLMError("Le nombre d'appels à réserver doit être positif ou nul.")

        with self._lock:
            if self._reservation_active:
                raise LLMError("Une réservation du budget LLM est déjà active.")

            available = self.max_calls - self.calls

            if count > available:
                raise LLMError(
                    f"Budget LLM insuffisant pour réserver {count} appel(s). "
                    f"Appels disponibles : {available}."
                )

            self.reserved_calls = count
            self._reservation_active = True

    def complete(
        self,
        system: str,
        prompt: str,
        max_tokens: int | None = None,
        *,
        conditional: bool = False,
    ) -> str:
        """Exécute un appel LLM en respectant le budget et les réservations (thread-safe)."""

        with self._lock:
            if self.calls >= self.max_calls:
                raise LLMError("Nombre maximal d'appels LLM atteint.")

            if conditional:
                available = self.max_calls - self.calls - self.reserved_calls

                if available <= 0:
                    raise LLMError(
                        "Aucun appel LLM supplémentaire disponible : "
                        "le budget restant est réservé aux appels initiaux."
                    )

            elif self._reservation_active and self.reserved_calls <= 0:
                raise LLMError("Aucun appel initial réservé disponible pour cet appel LLM.")

            output_limit = (
                self.max_output_tokens
                if max_tokens is None
                else min(max_tokens, self.max_output_tokens)
            )

            if output_limit <= 0:
                raise LLMError("La limite de tokens de sortie est invalide.")

            if not conditional and self._reservation_active:
                self.reserved_calls -= 1

            # Toute tentative consomme un appel, même en cas d'échec fournisseur.
            self.calls += 1
            try:
                return self._complete(system, prompt, output_limit)
            except Exception:
                self.failed_calls += 1
                raise

    def count_tokens(self, system: str, prompt: str) -> int:
        """Estimation locale et déterministe (aucun appel réseau) : ceil(len / 3)."""
        return ceil(len(f"{system}\n\n{prompt}") / 3)

    def safe_token_count(self, system: str, prompt: str) -> int:
        """Estimation locale avec marge de sécurité, sans lever d'exception."""
        estimated = self.count_tokens(system, prompt)
        if not isinstance(estimated, int) or estimated <= 0:
            raise LLMError("Estimation de tokens invalide pour le prompt.")
        return ceil(estimated * PROMPT_SAFETY_MARGIN)

    def ensure_prompt_fits(self, system: str, prompt: str) -> int:
        """Vérifie la taille estimée du prompt avec marge ; lève LLMError si dépassement."""
        safe = self.safe_token_count(system, prompt)
        if safe > self.max_input_tokens:
            raise LLMError(
                "Prompt trop volumineux : "
                f"{safe} tokens estimés (marge incluse), "
                f"limite configurée : {self.max_input_tokens}."
            )
        return safe

    @abstractmethod
    def _complete(
        self,
        system: str,
        prompt: str,
        max_tokens: int,
    ) -> str:
        """Exécute un appel auprès du fournisseur LLM."""
        ...


class GeminiLLM(BaseLLM):
    """Fournisseur Google Gemini via le paquet google-genai."""

    _thinking_level = "low"

    def __init__(
        self,
        api_key: str,
        model: str,
        max_calls: int,
        timeout: float,
        max_input_tokens: int = 12000,
        max_output_tokens: int = 6000,
        max_context_chars: int = 12000,
        thinking_level: str | None = "low",
        retry_attempts: int = 5,
    ) -> None:
        super().__init__(
            max_calls=max_calls,
            max_input_tokens=max_input_tokens,
            max_output_tokens=max_output_tokens,
            max_context_chars=max_context_chars,
        )
        # « low », « medium », « high »... ou vide/« off » pour ne pas envoyer de thinking_config
        # (nécessaire pour les modèles qui ne supportent pas thinking_level, ex. Gemini 2.5).
        self._thinking_level = (thinking_level or "").strip().lower()
        if self._thinking_level not in ALLOWED_THINKING_LEVELS:
            raise LLMError(
                f"Niveau de raisonnement LLM invalide : {thinking_level!r}. "
                "Valeurs acceptées : "
                + ", ".join(sorted(v or "vide" for v in ALLOWED_THINKING_LEVELS))
            )
        if not isinstance(model, str) or not model.strip() or any(ch.isspace() for ch in model):
            raise LLMError("Nom de modèle LLM vide ou invalide dans LLM_MODEL.")

        try:
            from google import genai
            from google.genai import types
        except ImportError as exc:
            raise LLMError("Le paquet `google-genai` n'est pas installé.") from exc

        try:
            self._client = genai.Client(
                api_key=api_key,
                http_options=types.HttpOptions(
                    timeout=int(timeout * 1000),
                    retry_options=types.HttpRetryOptions(
                        attempts=max(1, int(retry_attempts)),
                        initial_delay=2.0,
                        max_delay=20.0,
                        exp_base=2.0,
                        jitter=1.0,
                        http_status_codes=[
                            408,
                            429,
                            500,
                            502,
                            503,
                            504,
                        ],
                    ),
                ),
            )
        except Exception as exc:
            raise LLMError(f"Initialisation du client Gemini échouée : {exc}") from exc

        self._types = types
        self._model = model

    def count_tokens_remote(self, system: str, prompt: str) -> int:
        """Comptage officiel Gemini — diagnostic uniquement, jamais utilisé en planification."""

        combined_text = f"{system}\n\n{prompt}"

        try:
            response = self._client.models.count_tokens(
                model=self._model,
                contents=combined_text,
            )

            total_tokens = getattr(response, "total_tokens", None)

            if not isinstance(total_tokens, int) or total_tokens <= 0:
                raise LLMError("Gemini n'a pas retourné un nombre de tokens valide.")

            logger.debug(
                "Comptage Gemini : %s token(s) en entrée.",
                total_tokens,
            )

            return total_tokens

        except LLMError:
            raise

        except Exception as exc:
            logger.error(
                "Comptage des tokens avec Gemini échoué (type=%s).",
                type(exc).__name__,
            )

            raise LLMError(
                f"Impossible de compter les tokens du prompt avec Gemini : {exc}"
            ) from exc

    def _generation_options(self, system: str, max_tokens: int) -> dict:
        options = {
            "system_instruction": system,
            "max_output_tokens": max_tokens,
            "response_mime_type": "application/json",
        }
        if self._thinking_level and self._thinking_level not in {"off", "none", "disabled"}:
            level = getattr(self._types.ThinkingLevel, self._thinking_level.upper())
            options["thinking_config"] = self._types.ThinkingConfig(thinking_level=level)
        return options

    def _complete(
        self,
        system: str,
        prompt: str,
        max_tokens: int,
    ) -> str:
        """Envoie le prompt à Gemini et demande une réponse JSON."""

        try:
            response = self._client.models.generate_content(
                model=self._model,
                contents=prompt,
                config=self._types.GenerateContentConfig(
                    **self._generation_options(system, max_tokens)
                ),  # noqa: E501
            )

        except Exception as exc:
            detail = str(exc)
            logger.error(
                "Appel à l'API Gemini échoué (modèle=%s, type=%s, statut=%s).",
                self._model,
                type(exc).__name__,
                getattr(exc, "code", getattr(exc, "status_code", "inconnu")),
            )
            lowered = detail.lower()
            if any(
                word in lowered
                for word in ("not found", "invalid model", "404", "unknown model")
            ):
                detail = (
                    f"modèle configuré introuvable ou non pris en charge ({self._model}) : "
                    f"{detail}"
                )
            elif "429" in lowered or "resource_exhausted" in lowered or "quota" in lowered:
                detail = f"quota ou limitation de débit atteint : {detail}"
            raise LLMError(f"Erreur lors de l'appel à Gemini : {detail}") from exc

        # Diagnostic des métadonnées retournées par Gemini.
        candidates = getattr(response, "candidates", None) or []
        candidate = candidates[0] if candidates else None

        finish_reason = getattr(candidate, "finish_reason", None) if candidate is not None else None

        finish_reason_name = getattr(
            finish_reason,
            "name",
            str(finish_reason or "UNKNOWN"),
        )

        usage = getattr(response, "usage_metadata", None)

        prompt_tokens = getattr(usage, "prompt_token_count", None)
        output_tokens = getattr(usage, "candidates_token_count", None)
        total_tokens = getattr(usage, "total_token_count", None)

        if "MAX_TOKENS" in finish_reason_name.upper():
            logger.error(
                "Réponse Gemini tronquée : finish_reason=%s, "
                "prompt_tokens=%s, output_tokens=%s, total_tokens=%s",
                finish_reason_name,
                prompt_tokens,
                output_tokens,
                total_tokens,
            )

            raise LLMError(
                "La réponse Gemini a été tronquée : la limite de tokens "
                "de sortie a été atteinte. Augmentez llm_max_output_tokens "
                "ou réduisez la taille de la réponse demandée."
            )

        logger.info(
            "Réponse Gemini : finish_reason=%s, prompt_tokens=%s, "
            "output_tokens=%s, total_tokens=%s",
            finish_reason_name,
            prompt_tokens,
            output_tokens,
            total_tokens,
        )

        raw_text = response.text or ""

        if not raw_text.strip():
            logger.error(
                "Gemini a répondu sans contenu textuel : finish_reason=%s, modèle=%s, "
                "longueur_réponse=%s.",
                finish_reason_name,
                self._model,
                len(raw_text),
            )

            raise LLMError(
                "Gemini a retourné une réponse vide. Consultez les métadonnées de logs "
                "(finish_reason, modèle)."
            )

        return raw_text


class OfflineLLM(BaseLLM):
    """LLM factice : chaque appel échoue aussitôt, sans réseau ni consommation de quota.

    Sert à exécuter la partie déterministe de la revue (`--no-llm`) : les agents conservent leurs
    constats, la couverture est marquée « partielle » et la synthèse est le repli déterministe.
    """

    def __init__(self) -> None:
        super().__init__(max_calls=1000)

    def complete(
        self,
        system: str,
        prompt: str,
        max_tokens: int | None = None,
        *,
        conditional: bool = False,
    ) -> str:
        # Aucune tentative fournisseur : le compteur d'appels et le quota restent à zéro.
        raise LLMError("Mode hors ligne (--no-llm) : aucun appel LLM n'est effectué.")

    def _complete(self, system: str, prompt: str, max_tokens: int) -> str:
        raise LLMError("Mode hors ligne (--no-llm) : aucun appel LLM n'est effectué.")


def get_llm(settings: Settings | None = None) -> BaseLLM | None:
    """Retourne le LLM configuré, ou None si aucun n'est utilisable."""

    settings = settings or Settings()
    provider = settings.llm_provider.lower()

    if provider != "gemini":
        logger.warning(
            "Fournisseur LLM '%s' non implémenté : explications désactivées",
            provider,
        )
        return None

    if not settings.google_api_key or not settings.llm_model:
        logger.info("GOOGLE_API_KEY ou LLM_MODEL absent : explications désactivées")
        return None

    return GeminiLLM(
        api_key=settings.google_api_key,
        model=settings.llm_model,
        max_calls=settings.llm_max_calls_per_analysis,
        timeout=float(settings.llm_timeout_seconds or settings.tool_timeout_seconds),
        max_input_tokens=settings.llm_max_input_tokens,
        max_output_tokens=settings.llm_max_output_tokens,
        max_context_chars=settings.llm_max_context_chars,
        thinking_level=settings.llm_thinking_level,
        retry_attempts=settings.llm_retry_attempts,
    )
