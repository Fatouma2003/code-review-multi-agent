"""Tests du parseur Tree-sitter."""

import pytest
from src.core.exceptions import GrammarNotAvailableError
from src.language_engine.parser import TreeSitterParser


@pytest.fixture(scope="module")
def parser() -> TreeSitterParser:
    return TreeSitterParser()


def test_parse_valid_python(parser):
    tree = parser.parse("def f():\n    pass\n", "python")
    assert tree.root_node.type == "module"
    assert tree.root_node.has_error is False
    assert tree.root_node.children[0].type == "function_definition"


def test_parse_invalid_python_does_not_raise(parser):
    tree = parser.parse("def (:\n", "python")
    assert tree.root_node.has_error is True


def test_line_numbers_are_zero_based(parser):
    tree = parser.parse("x = 1\ndef f():\n    pass\n", "python")
    function_node = tree.root_node.children[1]
    assert function_node.type == "function_definition"
    # Tree-sitter compte les lignes à partir de 0 : il faudra ajouter 1 pour nos modèles.
    assert function_node.start_point.row == 1


def test_parse_non_ascii_source(parser):
    tree = parser.parse('x = "é"\n', "python")
    assert tree.root_node.has_error is False


def test_unknown_language_raises(parser):
    with pytest.raises(GrammarNotAvailableError):
        parser.parse("x", "cobol")


def test_is_available(parser):
    assert parser.is_available("python") is True
    assert parser.is_available("cobol") is False


def test_missing_grammar_module_is_reported():
    broken = TreeSitterParser({"fake": ("module_inexistant_xyz", "language")})
    assert broken.is_available("fake") is False
    with pytest.raises(GrammarNotAvailableError):
        broken.parse("x", "fake")

def test_empty_grammar_sources_means_no_grammar():
    empty = TreeSitterParser({})
    assert empty.is_available("python") is False