"""Tests de l'adaptateur Java."""

import pytest
from src.core.models import SymbolKind
from src.language_engine.adapters.java_adapter import JavaAdapter
from src.language_engine.parser import TreeSitterParser
from src.language_engine.registry import build_default_registry

SAMPLE = """\
package com.example.app;

import java.util.List;
import java.util.*;
import static org.junit.Assert.assertEquals;
import static com.example.Utils.*;

public class UserService extends Base {
    private final Repo repo;

    public UserService(Repo repo) {
        this.repo = repo;
    }

    public User find(int id) {
        return repo.get(id);
    }

    static class Helper {
        void assist() {}
    }
}

interface Shape {
    double area();
}

enum Color {
    RED, GREEN;

    String label() {
        return name();
    }
}

record Point(int x, int y) {
    double norm() {
        return Math.sqrt(x * x + y * y);
    }
}
"""


@pytest.fixture(scope="module")
def adapter() -> JavaAdapter:
    return JavaAdapter()


def test_extract_symbols(adapter):
    structure = adapter.extract_structure(SAMPLE, "UserService.java")
    symbols = [(s.name, s.kind, s.start_line, s.end_line, s.parent) for s in structure.symbols]
    assert symbols == [
        ("UserService", SymbolKind.CLASS, 8, 22, None),
        ("UserService", SymbolKind.METHOD, 11, 13, "UserService"),
        ("find", SymbolKind.METHOD, 15, 17, "UserService"),
        ("Helper", SymbolKind.CLASS, 19, 21, "UserService"),
        ("assist", SymbolKind.METHOD, 20, 20, "Helper"),
        ("Shape", SymbolKind.CLASS, 24, 26, None),
        ("area", SymbolKind.METHOD, 25, 25, "Shape"),
        ("Color", SymbolKind.CLASS, 28, 34, None),
        ("label", SymbolKind.METHOD, 31, 33, "Color"),
        ("Point", SymbolKind.CLASS, 36, 40, None),
        ("norm", SymbolKind.METHOD, 37, 39, "Point"),
    ]
    assert structure.language == "java"
    assert structure.has_syntax_errors is False


def test_extract_imports(adapter):
    structure = adapter.extract_structure(SAMPLE, "UserService.java")
    imports = [(i.module, i.names, i.is_relative, i.line) for i in structure.imports]
    assert imports == [
        ("java.util", ["List"], False, 3),
        ("java.util", ["*"], False, 4),
        ("org.junit.Assert", ["assertEquals"], False, 5),
        ("com.example.Utils", ["*"], False, 6),
    ]


def test_import_keeps_raw_text_as_evidence(adapter):
    structure = adapter.extract_structure("import java.util.List;\n", "A.java")
    assert structure.imports[0].raw == "import java.util.List;"


def test_syntax_error_gives_partial_result(adapter):
    structure = adapter.extract_structure("class {{{\n", "Bad.java")
    assert structure.has_syntax_errors is True


def test_empty_source(adapter):
    structure = adapter.extract_structure("", "Empty.java")
    assert structure.symbols == []
    assert structure.imports == []


def test_availability():
    assert JavaAdapter().is_available() is True
    assert JavaAdapter(TreeSitterParser({})).is_available() is False


def test_default_registry_contains_java():
    registry = build_default_registry()
    assert "java" in registry.registered_languages
    selection = registry.resolve(["java", "python"])
    assert sorted(selection.available) == ["java", "python"]