"""Tests du service LLM Gemini sans appel réel à l'API."""

from types import SimpleNamespace

import pytest
from src.services.llm_service import GeminiLLM, LLMError


class FakeGeminiModels:
    """Simule les méthodes models.count_tokens et models.generate_content."""

    def __init__(self, count_response=None, generation_response=None):
        self.count_response = count_response
        self.generation_response = generation_response
        self.count_calls = []
        self.generation_calls = []

    def count_tokens(self, **kwargs):
        self.count_calls.append(kwargs)
        return self.count_response

    def generate_content(self, **kwargs):
        self.generation_calls.append(kwargs)
        return self.generation_response


def make_gemini_instance(models):
    """Construit une instance Gemini sans initialiser de client réel."""

    llm = GeminiLLM.__new__(GeminiLLM)

    llm._client = SimpleNamespace(models=models)
    llm._model = "gemini-test"

    llm._types = SimpleNamespace(
        GenerateContentConfig=lambda **kwargs: kwargs,
        ThinkingConfig=lambda **kwargs: kwargs,
        ThinkingLevel=SimpleNamespace(LOW="LOW"),
    )

    return llm


def test_gemini_count_tokens_returns_api_token_count():
    """Le service doit retourner le nombre de tokens fourni par Gemini."""

    models = FakeGeminiModels(count_response=SimpleNamespace(total_tokens=123))

    llm = make_gemini_instance(models)

    result = llm.count_tokens(
        "Instructions système",
        "Prompt utilisateur",
    )

    assert result == 123
    assert len(models.count_calls) == 1

    call = models.count_calls[0]

    assert call["model"] == "gemini-test"
    assert call["contents"] == ("Instructions système\n\nPrompt utilisateur")


def test_gemini_count_tokens_rejects_invalid_count():
    """Un résultat de comptage invalide doit provoquer une erreur."""

    models = FakeGeminiModels(count_response=SimpleNamespace(total_tokens=None))

    llm = make_gemini_instance(models)

    with pytest.raises(LLMError, match="nombre de tokens valide"):
        llm.count_tokens("System", "Prompt")


def test_gemini_count_tokens_wraps_api_errors():
    """Une erreur du compteur Gemini doit être propagée sous forme LLMError."""

    class FailingModels:
        def count_tokens(self, **kwargs):
            raise RuntimeError("Erreur simulée du compteur")

    llm = make_gemini_instance(FailingModels())

    with pytest.raises(LLMError, match="Impossible de compter les tokens"):
        llm.count_tokens("System", "Prompt")


def test_gemini_rejects_max_tokens_truncated_response():
    """Une réponse tronquée par MAX_TOKENS ne doit jamais être acceptée."""

    response = SimpleNamespace(
        candidates=[SimpleNamespace(finish_reason=SimpleNamespace(name="MAX_TOKENS"))],
        usage_metadata=SimpleNamespace(
            prompt_token_count=100,
            candidates_token_count=50,
            total_token_count=150,
        ),
        text='{"explanations":',
    )

    models = FakeGeminiModels(generation_response=response)

    llm = make_gemini_instance(models)

    with pytest.raises(LLMError, match="réponse Gemini a été tronquée"):
        llm._complete(
            system="Instructions système",
            prompt="Prompt utilisateur",
            max_tokens=100,
        )

    assert len(models.generation_calls) == 1
