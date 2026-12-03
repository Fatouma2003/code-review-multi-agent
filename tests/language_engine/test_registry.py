"""Tests du registre des adaptateurs."""

import pytest
from src.core.models import FileStructure
from src.language_engine.base_adapter import LanguageAdapter
from src.language_engine.detector import LanguageDetector
from src.language_engine.registry import AdapterRegistry


class PythonStub(LanguageAdapter):
    language = "python"

    def extract_structure(self, source: str, path: str) -> FileStructure:
        return FileStructure(path=path, language=self.language)


class JavaScriptStub(LanguageAdapter):
    """Adaptateur dont les dépendances sont absentes."""

    language = "javascript"

    def is_available(self) -> bool:
        return False

    def extract_structure(self, source: str, path: str) -> FileStructure:
        return FileStructure(path=path, language=self.language)


@pytest.fixture
def registry() -> AdapterRegistry:
    reg = AdapterRegistry()
    reg.register(PythonStub())
    reg.register(JavaScriptStub())
    return reg


def test_register_and_get(registry):
    assert isinstance(registry.get("python"), PythonStub)
    assert registry.registered_languages == ["javascript", "python"]


def test_get_unknown_language_returns_none(registry):
    assert registry.get("cobol") is None


def test_duplicate_registration_is_rejected(registry):
    with pytest.raises(ValueError):
        registry.register(PythonStub())


def test_resolve_splits_languages(registry):
    selection = registry.resolve(["python", "javascript", "rust"])
    assert list(selection.available) == ["python"]
    assert selection.unavailable == ["javascript"]
    assert selection.missing == ["rust"]


def test_resolve_empty_input(registry):
    selection = registry.resolve([])
    assert selection.available == {}
    assert selection.unavailable == []
    assert selection.missing == []


def test_integration_with_detector(registry):
    detection = LanguageDetector().detect(["a.py", "b.js", "c.rs", "d.kt"])
    selection = registry.resolve(detection.languages)

    assert list(selection.available) == ["python"]
    assert selection.unavailable == ["javascript"]
    assert selection.missing == ["rust"]
    # Kotlin n'est même pas reconnu comme langage supporté : signalé par le détecteur
    assert "Kotlin" in detection.unsupported_files