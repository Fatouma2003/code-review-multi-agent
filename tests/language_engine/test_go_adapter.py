"""Tests de l'adaptateur Go."""

import pytest
from src.core.models import SymbolKind
from src.language_engine.adapters.go_adapter import GoAdapter
from src.language_engine.parser import TreeSitterParser

SAMPLE = """\
package main

import (
    "fmt"
    str "strings"
    _ "net/http/pprof"
)

import "os"

type Server struct {
    name string
}

type Handler interface {
    Handle()
}

type ID int

func (s *Server) Start() {}

func NewServer() *Server {
    return &Server{}
}
"""


@pytest.fixture(scope="module")
def adapter() -> GoAdapter:
    return GoAdapter()


def test_extract_symbols(adapter):
    structure = adapter.extract_structure(SAMPLE, "main.go")
    symbols = [(s.name, s.kind, s.start_line, s.end_line, s.parent) for s in structure.symbols]
    assert symbols == [
        ("Server", SymbolKind.CLASS, 11, 13, None),
        ("Handler", SymbolKind.CLASS, 15, 17, None),  # `type ID int` n'est pas retenu
        ("Start", SymbolKind.METHOD, 21, 21, "Server"),  # rattachée au type du récepteur
        ("NewServer", SymbolKind.FUNCTION, 23, 25, None),
    ]
    assert structure.language == "go"
    assert structure.has_syntax_errors is False


def test_extract_imports(adapter):
    structure = adapter.extract_structure(SAMPLE, "main.go")
    imports = [(i.module, i.line) for i in structure.imports]
    assert imports == [("fmt", 4), ("strings", 5), ("net/http/pprof", 6), ("os", 9)]


def test_syntax_error_gives_partial_result(adapter):
    assert adapter.extract_structure("func {{{\n", "bad.go").has_syntax_errors is True


def test_availability():
    assert GoAdapter().is_available() is True
    assert GoAdapter(TreeSitterParser({})).is_available() is False
