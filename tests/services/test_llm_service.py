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


def test_gemini_remote_count_tokens_returns_api_token_count():
    """Le service doit retourner le nombre de tokens fourni par Gemini."""

    models = FakeGeminiModels(count_response=SimpleNamespace(total_tokens=123))

    llm = make_gemini_instance(models)

    result = llm.count_tokens_remote(
        "Instructions système",
        "Prompt utilisateur",
    )

    assert result == 123
    assert len(models.count_calls) == 1

    call = models.count_calls[0]

    assert call["model"] == "gemini-test"
    assert call["contents"] == ("Instructions système\n\nPrompt utilisateur")


def test_gemini_remote_count_tokens_rejects_invalid_count():
    """Un résultat de comptage invalide doit provoquer une erreur."""

    models = FakeGeminiModels(count_response=SimpleNamespace(total_tokens=None))

    llm = make_gemini_instance(models)

    with pytest.raises(LLMError, match="nombre de tokens valide"):
        llm.count_tokens_remote("System", "Prompt")


def test_gemini_remote_count_tokens_wraps_api_errors():
    """Une erreur du compteur Gemini doit être propagée sous forme LLMError."""

    class FailingModels:
        def count_tokens(self, **kwargs):
            raise RuntimeError("Erreur simulée du compteur")

    llm = make_gemini_instance(FailingModels())

    with pytest.raises(LLMError, match="Impossible de compter les tokens"):
        llm.count_tokens_remote("System", "Prompt")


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


def test_gemini_local_count_tokens_never_calls_network():
    models = FakeGeminiModels(count_response=SimpleNamespace(total_tokens=999))
    llm = make_gemini_instance(models)
    llm.max_input_tokens = 12000
    result = llm.count_tokens("System", "Prompt")
    assert len(models.count_calls) == 0
    assert result > 0
    assert llm.ensure_prompt_fits("System", "Prompt") > 0


def test_local_count_tokens_is_configured_without_network_on_ten_threads():
    import threading
    from concurrent.futures import ThreadPoolExecutor

    from src.services.llm_service import BaseLLM

    class SlowLLM(BaseLLM):
        def __init__(self):
            super().__init__(max_calls=3)
            self.lock = threading.Lock()
            self.started = 0

        def _complete(self, system, prompt, max_tokens):
            with self.lock:
                self.started += 1
            import time

            time.sleep(0.01)
            return "ok"

    llm = SlowLLM()
    successes = 0
    errors = 0

    def call(index):
        try:
            llm.complete("system", f"prompt {index}")
            return True
        except LLMError:
            return False

    with ThreadPoolExecutor(max_workers=10) as pool:
        results = list(pool.map(call, range(10)))
    successes = sum(results)
    errors = len(results) - successes
    assert successes == 3
    assert errors == 7
    assert llm.calls == 3 and llm.started == 3 and llm.failed_calls == 0


def test_retry_configuration_includes_http_429(monkeypatch):
    import sys
    import types

    class FakeHttpRetry:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

    class FakeHttpOptions:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

    captured = {}
    google = types.ModuleType("google")
    genai = types.ModuleType("google.genai")
    gtypes = types.ModuleType("google.genai.types")
    gtypes.HttpOptions = FakeHttpOptions
    gtypes.HttpRetryOptions = FakeHttpRetry

    class Client:
        def __init__(self, api_key=None, http_options=None):
            captured["http_options"] = http_options

    genai.Client = Client
    genai.types = gtypes
    google.genai = genai
    monkeypatch.setitem(sys.modules, "google", google)
    monkeypatch.setitem(sys.modules, "google.genai", genai)
    monkeypatch.setitem(sys.modules, "google.genai.types", gtypes)

    GeminiLLM(api_key="k", model="m", max_calls=3, timeout=10, retry_attempts=4)
    retry = captured["http_options"].kwargs["retry_options"].kwargs
    assert retry["attempts"] == 4
    assert 429 in retry["http_status_codes"]
    assert {500, 502, 503, 504}.issubset(set(retry["http_status_codes"]))


def test_gemini_logs_never_contain_raw_response_content(caplog):
    secret = "SECRET-CONTENU-BRUT-12345"
    response = SimpleNamespace(
        candidates=[SimpleNamespace(finish_reason=SimpleNamespace(name="STOP"))],
        usage_metadata=SimpleNamespace(
            prompt_token_count=10, candidates_token_count=5, total_token_count=15
        ),
        text='{"explanations":{"x":"' + secret + '"}}',
    )
    llm = make_gemini_instance(FakeGeminiModels(generation_response=response))
    llm._model = "gemini-test"
    llm._thinking_level = "off"
    with caplog.at_level("DEBUG"):
        raw = llm._complete("system", "prompt", 100)
    assert secret in raw
    assert secret not in caplog.text
    assert "finish_reason" in caplog.text


def test_ensure_prompt_fits_rejects_oversized_prompt():
    from src.services.llm_service import BaseLLM

    class Dummy(BaseLLM):
        def _complete(self, system, prompt, max_tokens):
            return "ok"

    llm = Dummy(max_calls=1, max_input_tokens=20)
    with pytest.raises(LLMError, match="Prompt trop volumineux"):
        llm.ensure_prompt_fits("system", "x" * 500)
