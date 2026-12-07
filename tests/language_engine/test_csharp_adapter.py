"""Tests de l'adaptateur C#."""

import pytest
from src.core.models import SymbolKind
from src.language_engine.adapters.csharp_adapter import CSharpAdapter
from src.language_engine.parser import TreeSitterParser

SAMPLE = """\
using System;
using System.Collections.Generic;
using static System.Math;
using Alias = Company.Tools;

namespace App.Services
{
    public interface IShape
    {
        double Area();
    }

    public class UserService : Base
    {
        public UserService() { }

        public User Find(int id)
        {
            return null;
        }
    }

    public record Point(int X, int Y);

    public enum Color { Red, Green }
}
"""


@pytest.fixture(scope="module")
def adapter() -> CSharpAdapter:
    return CSharpAdapter()


def test_extract_symbols(adapter):
    structure = adapter.extract_structure(SAMPLE, "UserService.cs")
    symbols = [(s.name, s.kind, s.start_line, s.end_line, s.parent) for s in structure.symbols]
    assert symbols == [
        ("IShape", SymbolKind.CLASS, 8, 11, None),
        ("Area", SymbolKind.METHOD, 10, 10, "IShape"),
        ("UserService", SymbolKind.CLASS, 13, 21, None),
        ("UserService", SymbolKind.METHOD, 15, 15, "UserService"),
        ("Find", SymbolKind.METHOD, 17, 20, "UserService"),
        ("Point", SymbolKind.CLASS, 23, 23, None),
        ("Color", SymbolKind.CLASS, 25, 25, None),
    ]
    assert structure.language == "csharp"
    assert structure.has_syntax_errors is False


def test_extract_usings(adapter):
    structure = adapter.extract_structure(SAMPLE, "UserService.cs")
    imports = [(i.module, i.is_relative, i.line) for i in structure.imports]
    assert imports == [
        ("System", False, 1),
        ("System.Collections.Generic", False, 2),
        ("System.Math", False, 3),
        ("Company.Tools", False, 4),  # l'alias est ignoré, on garde le namespace
    ]


def test_syntax_error_gives_partial_result(adapter):
    assert adapter.extract_structure("class {{{\n", "Bad.cs").has_syntax_errors is True


def test_availability():
    assert CSharpAdapter().is_available() is True
    assert CSharpAdapter(TreeSitterParser({})).is_available() is False
