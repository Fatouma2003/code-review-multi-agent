"""Options de robustesse du client Gemini et contrôle de la connexion."""

import sys
import types

import pytest
from config.settings import Settings
from src.services.llm_service import GeminiLLM, get_llm


class FakeHttpRetry:
    def __init__(self, **kwargs):
        self.kwargs = kwargs


class FakeHttpOptions:
    def __init__(self, **kwargs):
        self.kwargs = kwargs


def install_fake_genai(monkeypatch, captured):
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


def test_retry_attempts_and_timeout_are_configurable(monkeypatch):
    captured = {}
    install_fake_genai(monkeypatch, captured)
    GeminiLLM(api_key="k", model="m", max_calls=3, timeout=45, retry_attempts=2)
    options = captured["http_options"].kwargs
    assert options["timeout"] == 45000  # millisecondes
    assert options["retry_options"].kwargs["attempts"] == 2


def test_get_llm_uses_llm_specific_settings(monkeypatch):
    captured = {}
    install_fake_genai(monkeypatch, captured)
    settings = Settings(
        _env_file=None, github_token="x", google_api_key="k", llm_model="m",
        tool_timeout_seconds=120, llm_timeout_seconds=30, llm_retry_attempts=3,
    )  # fmt: skip
    assert get_llm(settings) is not None
    options = captured["http_options"].kwargs
    assert options["timeout"] == 30000 and options["retry_options"].kwargs["attempts"] == 3


def test_default_timeout_falls_back_to_tool_timeout(monkeypatch):
    captured = {}
    install_fake_genai(monkeypatch, captured)
    settings = Settings(_env_file=None, github_token="x", google_api_key="k", llm_model="m")
    get_llm(settings)
    assert captured["http_options"].kwargs["timeout"] == 120000
    assert captured["http_options"].kwargs["retry_options"].kwargs["attempts"] == 5


def test_retry_attempts_setting_is_bounded():
    with pytest.raises(ValueError):
        Settings(
            _env_file=None,
            github_token="x",
            google_api_key="k",
            llm_model="m",
            llm_retry_attempts=0,
        )
