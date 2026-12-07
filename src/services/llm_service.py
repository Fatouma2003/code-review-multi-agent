
"""Abstraction du fournisseur LLM : les agents ne dépendent d'aucun fournisseur précis.

Le fournisseur Gemini est implémenté via le SDK Google Gen AI.
Les agents utilisent uniquement l'interface commune BaseLLM.
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod

from config.settings import Settings

logger = logging.getLogger(__name__)


class LLMError(RuntimeError):
    """Erreur d'appel au LLM (clé absente, limite atteinte, erreur API...)."""


class BaseLLM(ABC):
    """Interface minimale commune à tous les fournisseurs, avec budget d'appels."""

    def __init__(self, max_calls: int) -> None:
        self.max_calls = max_calls
        self.calls = 0

    def complete(self, system: str, prompt: str, max_tokens: int = 1500) -> str:
        if self.calls >= self.max_calls:
            raise LLMError("Nombre maximal d'appels LLM atteint")
        self.calls += 1
        return self._complete(system, prompt, max_tokens)

    @abstractmethod
    def _complete(self, system: str, prompt: str, max_tokens: int) -> str:
        ...


class GeminiLLM(BaseLLM):
    """Fournisseur Google Gemini via le paquet google-genai."""

    def __init__(
        self,
        api_key: str,
        model: str,
        max_calls: int,
        timeout: float,
    ) -> None:
        super().__init__(max_calls)

        try:
            from google import genai
            from google.genai import types
        except ImportError as exc:
            raise LLMError(
                "Le paquet `google-genai` n'est pas installé"
            ) from exc

        try:
            self._client = genai.Client(
                api_key=api_key,
                http_options=types.HttpOptions(
                    timeout=int(timeout * 1000)
                ),
            )
        except Exception as exc:
            raise LLMError(f"Initialisation du client Gemini échouée : {exc}") from exc

        self._types = types
        self._model = model

    def _complete(self, system: str, prompt: str, max_tokens: int) -> str:
        try:
            response = self._client.models.generate_content(
                model=self._model,
                contents=prompt,
                config=self._types.GenerateContentConfig(
                    system_instruction=system,
                    max_output_tokens=max_tokens,
                ),
            )
        except Exception as exc:
            raise LLMError(f"Appel Gemini échoué : {exc}") from exc

        return response.text or ""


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
        logger.info(
            "GOOGLE_API_KEY ou LLM_MODEL absent : explications désactivées"
        )
        return None

    return GeminiLLM(
        api_key=settings.google_api_key,
        model=settings.llm_model,
        max_calls=settings.llm_max_calls_per_analysis,
        timeout=float(settings.tool_timeout_seconds),
    )
