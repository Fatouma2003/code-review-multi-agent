"""Tests de l'adaptateur Ruby."""

import pytest
from src.core.models import SymbolKind
from src.language_engine.adapters.ruby_adapter import RubyAdapter
from src.language_engine.parser import TreeSitterParser

SAMPLE = """\
require 'json'
require_relative 'lib/helper'

module Billing
  class Invoice < Base
    def total
      1
    end

    def self.build
      new
    end
  end
end

def standalone
end
"""


@pytest.fixture(scope="module")
def adapter() -> RubyAdapter:
    return RubyAdapter()


def test_extract_symbols(adapter):
    structure = adapter.extract_structure(SAMPLE, "invoice.rb")
    symbols = [(s.name, s.kind, s.start_line, s.end_line, s.parent) for s in structure.symbols]
    assert symbols == [
        ("Billing", SymbolKind.CLASS, 4, 14, None),
        ("Invoice", SymbolKind.CLASS, 5, 13, "Billing"),
        ("total", SymbolKind.METHOD, 6, 8, "Invoice"),
        ("build", SymbolKind.METHOD, 10, 12, "Invoice"),  # méthode de classe (self.)
        ("standalone", SymbolKind.FUNCTION, 16, 17, None),
    ]
    assert structure.language == "ruby"
    assert structure.has_syntax_errors is False


def test_extract_requires(adapter):
    structure = adapter.extract_structure(SAMPLE, "invoice.rb")
    imports = [(i.module, i.is_relative, i.line) for i in structure.imports]
    assert imports == [("json", False, 1), ("lib/helper", True, 2)]


def test_dynamic_require_is_ignored(adapter):
    assert adapter.extract_structure("require name\n", "a.rb").imports == []


def test_availability():
    assert RubyAdapter().is_available() is True
    assert RubyAdapter(TreeSitterParser({})).is_available() is False
