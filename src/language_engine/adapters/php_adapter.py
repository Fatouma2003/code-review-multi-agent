"""Adaptateur PHP : classes, fonctions, méthodes, `use` et `require`/`include`."""

from __future__ import annotations

import re

from tree_sitter import Node

from src.core.models import FileStructure, ImportStatement
from src.language_engine.ast_helpers import node_text
from src.language_engine.base_adapter import LanguageAdapter
from src.language_engine.parser import TreeSitterParser
from src.language_engine.tree_walker import WalkRules, extract_with_rules, make_import

_USE_PREFIX = re.compile(r"^\s*use\s+(?:(?:function|const)\s+)?", re.IGNORECASE)
_AS_ALIAS = re.compile(r"\s+as\s+", re.IGNORECASE)
_QUOTED = re.compile(r"""['"]([^'"]+)['"]""")


def _without_alias(clause: str) -> str:
    return _AS_ALIAS.split(clause)[0].strip()


def _parse_use(node: Node) -> list[ImportStatement]:
    """`use A\\B\\C;`, `use A\\B\\{C, D as E};`, `use function A\\f;`."""
    text = _USE_PREFIX.sub("", node_text(node)).strip().rstrip(";").strip()
    if "{" in text:
        prefix, _, rest = text.partition("{")
        module = prefix.strip().strip("\\")
        names = [_without_alias(part) for part in rest.rsplit("}", 1)[0].split(",")]
        return [make_import(module, node, [name for name in names if name])]

    imports = []
    for clause in text.split(","):
        full = _without_alias(clause).strip("\\")
        if not full:
            continue
        module, _, last = full.rpartition("\\")
        imports.append(make_import(module or full, node, [last] if module else []))
    return imports


def _parse_include(node: Node) -> list[ImportStatement]:
    """`require 'x.php'`, `include_once __DIR__ . '/x.php'` (chemins dynamiques ignorés)."""
    text = node_text(node)
    match = _QUOTED.search(text)
    if match is None:
        return []
    path = match.group(1)
    relative = path.startswith(".") or "__DIR__" in text or "dirname(" in text
    return [make_import(path, node, is_relative=relative)]


def _parse_import(node: Node) -> list[ImportStatement]:
    if node.type == "namespace_use_declaration":
        return _parse_use(node)
    return _parse_include(node)


_RULES = WalkRules(
    type_nodes=frozenset(
        {"class_declaration", "interface_declaration", "trait_declaration", "enum_declaration"}
    ),
    function_nodes=frozenset({"function_definition", "method_declaration"}),
    import_nodes=frozenset(
        {
            "namespace_use_declaration",
            "include_expression",
            "include_once_expression",
            "require_expression",
            "require_once_expression",
        }
    ),
    parse_import=_parse_import,
)


class PHPAdapter(LanguageAdapter):
    """Adaptateur pour le langage PHP."""

    language = "php"

    def __init__(self, parser: TreeSitterParser | None = None) -> None:
        super().__init__()
        self._parser = parser or TreeSitterParser()

    def is_available(self) -> bool:
        return self._parser.is_available(self.language)

    def extract_structure(self, source: str, path: str) -> FileStructure:
        return extract_with_rules(self._parser, self.language, self.language, _RULES, source, path)
