"""Tests de l'adaptateur PHP."""

import pytest
from src.core.models import SymbolKind
from src.language_engine.adapters.php_adapter import PHPAdapter
from src.language_engine.parser import TreeSitterParser

SAMPLE = r"""<?php
namespace App\Services;

use App\Models\User;
use App\Models\{Post, Comment as C};

require_once 'vendor/autoload.php';

class UserService extends Base {
    public function find(int $id) {
        return null;
    }
}

interface Shape {
    public function area();
}

trait Loggable {
    public function log() {}
}

function helper() {}
"""


@pytest.fixture(scope="module")
def adapter() -> PHPAdapter:
    return PHPAdapter()


def test_extract_symbols(adapter):
    structure = adapter.extract_structure(SAMPLE, "UserService.php")
    symbols = [(s.name, s.kind, s.start_line, s.end_line, s.parent) for s in structure.symbols]
    assert symbols == [
        ("UserService", SymbolKind.CLASS, 9, 13, None),
        ("find", SymbolKind.METHOD, 10, 12, "UserService"),
        ("Shape", SymbolKind.CLASS, 15, 17, None),
        ("area", SymbolKind.METHOD, 16, 16, "Shape"),
        ("Loggable", SymbolKind.CLASS, 19, 21, None),
        ("log", SymbolKind.METHOD, 20, 20, "Loggable"),
        ("helper", SymbolKind.FUNCTION, 23, 23, None),
    ]
    assert structure.language == "php"
    assert structure.has_syntax_errors is False


def test_extract_imports(adapter):
    structure = adapter.extract_structure(SAMPLE, "UserService.php")
    imports = [(i.module, i.names, i.is_relative, i.line) for i in structure.imports]
    assert imports == [
        ("App\\Models", ["User"], False, 4),
        ("App\\Models", ["Post", "Comment"], False, 5),  # `use A\{B, C as D}` : alias ignoré
        ("vendor/autoload.php", [], False, 7),
    ]


def test_dynamic_include_is_ignored(adapter):
    structure = adapter.extract_structure("<?php\nrequire $path;\n", "a.php")
    assert structure.imports == []


def test_availability():
    assert PHPAdapter().is_available() is True
    assert PHPAdapter(TreeSitterParser({})).is_available() is False
