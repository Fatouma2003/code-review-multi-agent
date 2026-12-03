"""Tests du contrat LanguageAdapter et des modèles partagés."""

import pytest
from pydantic import ValidationError
from src.core.models import CodeSymbol, FileStructure, SymbolKind
from src.language_engine.base_adapter import LanguageAdapter


class DummyAdapter(LanguageAdapter):
    language = "dummy"

    def extract_structure(self, source: str, path: str) -> FileStructure:
        symbol = CodeSymbol(name="f", kind=SymbolKind.FUNCTION, start_line=1, end_line=2)
        return FileStructure(path=path, language=self.language, symbols=[symbol])


class NoLanguageAdapter(LanguageAdapter):
    def extract_structure(self, source: str, path: str) -> FileStructure:
        return FileStructure(path=path, language="x")


def test_abstract_class_cannot_be_instantiated():
    with pytest.raises(TypeError):
        LanguageAdapter()


def test_adapter_without_language_is_rejected():
    with pytest.raises(TypeError):
        NoLanguageAdapter()


def test_concrete_adapter_works():
    adapter = DummyAdapter()
    assert adapter.is_available() is True
    structure = adapter.extract_structure("def f(): ...", "a.dummy")
    assert structure.language == "dummy"
    assert structure.symbols[0].name == "f"
    assert structure.has_syntax_errors is False


def test_symbol_rejects_line_zero():
    with pytest.raises(ValidationError):
        CodeSymbol(name="f", kind=SymbolKind.FUNCTION, start_line=0, end_line=1)


def test_symbol_rejects_inverted_lines():
    with pytest.raises(ValidationError):
        CodeSymbol(name="f", kind=SymbolKind.FUNCTION, start_line=10, end_line=5)