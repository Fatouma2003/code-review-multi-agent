"""Tests de l'adaptateur C."""

import pytest
from src.core.models import SymbolKind
from src.language_engine.adapters.c_adapter import CAdapter
from src.language_engine.parser import TreeSitterParser

SAMPLE = """\
#include <stdio.h>
#include "utils/helper.h"

struct Point {
    int x;
};

struct Forward;

static int add(int a, int b) {
    return a + b;
}

char *name(void) {
    return "x";
}

int main(void) {
    return 0;
}
"""


@pytest.fixture(scope="module")
def adapter() -> CAdapter:
    return CAdapter()


def test_extract_symbols(adapter):
    structure = adapter.extract_structure(SAMPLE, "main.c")
    symbols = [(s.name, s.kind, s.start_line, s.end_line, s.parent) for s in structure.symbols]
    assert symbols == [
        ("Point", SymbolKind.CLASS, 4, 6, None),  # `struct Forward;` n'a pas de corps : ignoré
        ("add", SymbolKind.FUNCTION, 10, 12, None),
        ("name", SymbolKind.FUNCTION, 14, 16, None),  # déclarateur pointeur
        ("main", SymbolKind.FUNCTION, 18, 20, None),
    ]
    assert structure.language == "c"
    assert structure.has_syntax_errors is False


def test_extract_includes(adapter):
    structure = adapter.extract_structure(SAMPLE, "main.c")
    imports = [(i.module, i.is_relative, i.line) for i in structure.imports]
    assert imports == [("stdio.h", False, 1), ("utils/helper.h", True, 2)]
    assert structure.imports[1].raw == '#include "utils/helper.h"'


def test_syntax_error_gives_partial_result(adapter):
    assert adapter.extract_structure("int main( {{{\n", "bad.c").has_syntax_errors is True


def test_empty_source(adapter):
    structure = adapter.extract_structure("", "empty.c")
    assert structure.symbols == [] and structure.imports == []


def test_availability():
    assert CAdapter().is_available() is True
    assert CAdapter(TreeSitterParser({})).is_available() is False
