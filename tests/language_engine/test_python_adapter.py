"""Tests de l'adaptateur Python."""

import pytest
from src.core.models import SymbolKind
from src.language_engine.adapters.python_adapter import PythonAdapter
from src.language_engine.parser import TreeSitterParser
from src.language_engine.registry import build_default_registry

SAMPLE = """\
import os
import sys as system, json
from collections import OrderedDict, defaultdict as dd
from . import sibling
from ..pkg.utils import helper
from typing import *


class Service(Base):
    def run(self):
        def inner():
            return 1
        return inner()

    async def fetch(self):
        pass


@decorator
def top_level(x):
    return x
"""


@pytest.fixture(scope="module")
def adapter() -> PythonAdapter:
    return PythonAdapter()


def test_extract_symbols(adapter):
    structure = adapter.extract_structure(SAMPLE, "sample.py")
    symbols = [
        (s.name, s.kind, s.start_line, s.end_line, s.parent) for s in structure.symbols
    ]
    assert symbols == [
        ("Service", SymbolKind.CLASS, 9, 16, None),
        ("run", SymbolKind.METHOD, 10, 13, "Service"),
        ("inner", SymbolKind.FUNCTION, 11, 12, None),
        ("fetch", SymbolKind.METHOD, 15, 16, "Service"),
        ("top_level", SymbolKind.FUNCTION, 20, 21, None),
    ]
    assert structure.language == "python"
    assert structure.path == "sample.py"
    assert structure.has_syntax_errors is False


def test_extract_imports(adapter):
    structure = adapter.extract_structure(SAMPLE, "sample.py")
    imports = [(i.module, i.names, i.is_relative, i.line) for i in structure.imports]
    assert imports == [
        ("os", [], False, 1),
        ("sys", [], False, 2),
        ("json", [], False, 2),
        ("collections", ["OrderedDict", "defaultdict"], False, 3),
        (".", ["sibling"], True, 4),
        ("..pkg.utils", ["helper"], True, 5),
        ("typing", ["*"], False, 6),
    ]


def test_import_keeps_raw_text_as_evidence(adapter):
    structure = adapter.extract_structure("import os\n", "a.py")
    assert structure.imports[0].raw == "import os"


def test_syntax_error_gives_partial_result(adapter):
    structure = adapter.extract_structure("def (:\n", "bad.py")
    assert structure.has_syntax_errors is True


def test_empty_source(adapter):
    structure = adapter.extract_structure("", "empty.py")
    assert structure.symbols == []
    assert structure.imports == []
    assert structure.has_syntax_errors is False


def test_deeply_nested_source_does_not_crash(adapter):
    source = "x = " + "(" * 1000 + "1" + ")" * 1000 + "\n"
    structure = adapter.extract_structure(source, "deep.py")
    assert structure.symbols == []


def test_availability():
    assert PythonAdapter().is_available() is True
    assert PythonAdapter(TreeSitterParser({})).is_available() is False


def test_default_registry_contains_python():
    registry = build_default_registry()
    assert isinstance(registry.get("python"), PythonAdapter)
    selection = registry.resolve(["python", "java"])
    assert list(selection.available) == ["python"]
    assert selection.missing == ["java"]