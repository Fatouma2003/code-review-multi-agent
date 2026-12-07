"""Adaptateur Ruby : classes, modules, méthodes et `require` via Tree-sitter."""

from __future__ import annotations

import re

from tree_sitter import Node

from src.core.models import FileStructure, ImportStatement
from src.language_engine.ast_helpers import node_text
from src.language_engine.base_adapter import LanguageAdapter
from src.language_engine.parser import TreeSitterParser
from src.language_engine.tree_walker import WalkRules, default_name, extract_with_rules, make_import

_REQUIRE_METHODS = frozenset({"require", "require_relative", "load"})
_QUOTED = re.compile(r"""['"]([^'"]+)['"]""")


def _parse_require(node: Node) -> list[ImportStatement]:
    """`require 'x'`, `require_relative 'x'`, `load 'x'` (arguments littéraux uniquement)."""
    if node.child_by_field_name("receiver") is not None:
        return []
    method = node_text(node.child_by_field_name("method"))
    if method not in _REQUIRE_METHODS:
        return []
    match = _QUOTED.search(node_text(node.child_by_field_name("arguments")))
    if match is None:
        return []
    return [make_import(match.group(1), node, is_relative=method != "require")]


def _short_name(node: Node) -> str:
    """`Billing::Invoice` -> `Invoice`."""
    return default_name(node).split("::")[-1].strip()


_RULES = WalkRules(
    type_nodes=frozenset({"class", "module"}),
    function_nodes=frozenset({"method", "singleton_method"}),
    import_nodes=frozenset({"call"}),
    parse_import=_parse_require,
    name_of=_short_name,
)


class RubyAdapter(LanguageAdapter):
    """Adaptateur pour le langage Ruby."""

    language = "ruby"

    def __init__(self, parser: TreeSitterParser | None = None) -> None:
        super().__init__()
        self._parser = parser or TreeSitterParser()

    def is_available(self) -> bool:
        return self._parser.is_available(self.language)

    def extract_structure(self, source: str, path: str) -> FileStructure:
        return extract_with_rules(self._parser, self.language, self.language, _RULES, source, path)
