"""Adaptateur C# : types, méthodes et directives `using` via Tree-sitter."""

from __future__ import annotations

import re

from tree_sitter import Node

from src.core.models import FileStructure, ImportStatement
from src.language_engine.ast_helpers import node_text
from src.language_engine.base_adapter import LanguageAdapter
from src.language_engine.parser import TreeSitterParser
from src.language_engine.tree_walker import WalkRules, extract_with_rules, make_import

# `using X;`, `using static X.Y;`, `using Alias = X.Y;`, `global using X;`
_USING = re.compile(
    r"^\s*(?:global\s+)?using\s+(?:static\s+)?(?:\w+\s*=\s*)?([\w.]+)\s*;", re.DOTALL
)


def _parse_using(node: Node) -> list[ImportStatement]:
    match = _USING.match(node_text(node))
    return [make_import(match.group(1), node)] if match else []


_RULES = WalkRules(
    type_nodes=frozenset(
        {
            "class_declaration",
            "interface_declaration",
            "struct_declaration",
            "record_declaration",
            "record_struct_declaration",
            "enum_declaration",
        }
    ),
    function_nodes=frozenset(
        {
            "method_declaration",
            "constructor_declaration",
            "destructor_declaration",
            "local_function_statement",
        }
    ),
    import_nodes=frozenset({"using_directive"}),
    parse_import=_parse_using,
)


class CSharpAdapter(LanguageAdapter):
    """Adaptateur pour le langage C#."""

    language = "csharp"

    def __init__(self, parser: TreeSitterParser | None = None) -> None:
        super().__init__()
        self._parser = parser or TreeSitterParser()

    def is_available(self) -> bool:
        return self._parser.is_available(self.language)

    def extract_structure(self, source: str, path: str) -> FileStructure:
        return extract_with_rules(self._parser, self.language, self.language, _RULES, source, path)
