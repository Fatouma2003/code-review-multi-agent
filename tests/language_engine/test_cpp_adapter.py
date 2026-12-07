"""Tests de l'adaptateur C++."""

import pytest
from src.core.models import SymbolKind
from src.language_engine.adapters.cpp_adapter import CppAdapter
from src.language_engine.parser import TreeSitterParser

SAMPLE = """\
#include <vector>
#include "models/user.hpp"

namespace app {

class UserService : public Base {
public:
    UserService() {}
    int find(int id) { return id; }
};

}

int UserService::count() { return 0; }

template <typename T>
void Box<T>::put(T v) {}

void helper() {}
"""


@pytest.fixture(scope="module")
def adapter() -> CppAdapter:
    return CppAdapter()


def test_extract_symbols(adapter):
    structure = adapter.extract_structure(SAMPLE, "service.cpp")
    symbols = [(s.name, s.kind, s.start_line, s.end_line, s.parent) for s in structure.symbols]
    assert symbols == [
        ("UserService", SymbolKind.CLASS, 6, 10, None),
        ("UserService", SymbolKind.METHOD, 8, 8, "UserService"),  # constructeur
        ("find", SymbolKind.METHOD, 9, 9, "UserService"),
        ("count", SymbolKind.METHOD, 14, 14, "UserService"),  # défini hors de la classe
        ("put", SymbolKind.METHOD, 17, 17, "Box"),  # template : `Box<T>` -> `Box`
        ("helper", SymbolKind.FUNCTION, 19, 19, None),
    ]
    assert structure.language == "cpp"
    assert structure.has_syntax_errors is False


def test_extract_includes(adapter):
    structure = adapter.extract_structure(SAMPLE, "service.cpp")
    imports = [(i.module, i.is_relative, i.line) for i in structure.imports]
    assert imports == [("vector", False, 1), ("models/user.hpp", True, 2)]


def test_syntax_error_gives_partial_result(adapter):
    assert adapter.extract_structure("class {{{\n", "bad.cpp").has_syntax_errors is True


def test_availability():
    assert CppAdapter().is_available() is True
    assert CppAdapter(TreeSitterParser({})).is_available() is False
