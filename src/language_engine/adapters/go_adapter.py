"""Adaptateur Go : structs, interfaces, fonctions, méthodes et imports via Tree-sitter."""

from __future__ import annotations

import re

from tree_sitter import Node

from src.core.models import FileStructure, ImportStatement
from src.language_engine.ast_helpers import node_text
from src.language_engine.base_adapter import LanguageAdapter
from src.language_engine.parser import TreeSitterParser
from src.language_engine.tree_walker import (
    WalkRules,
    default_name,
    descendants,
    extract_with_rules,
    make_import,
)

# `(s *Server)`, `(s Server)`, `(Server)`, `(s *Server[T])` -> `Server`
_RECEIVER = re.compile(r"\*?\s*([A-Za-z_]\w*)(?:\[[^\]]*\])?\s*\)\s*$")
_STRUCTURED_TYPES = frozenset({"struct_type", "interface_type"})


def _parse_imports(node: Node) -> list[ImportStatement]:
    """Un ImportStatement par `import_spec` (gère `import "x"` et `import ( ... )`)."""
    imports = []
    for spec in descendants(node, frozenset({"import_spec"})):
        module = node_text(spec.child_by_field_name("path")).strip().strip('"`')
        if module:
            imports.append(make_import(module, spec, is_relative=module.startswith(".")))
    return imports


def _is_struct_or_interface(node: Node) -> bool:
    type_node = node.child_by_field_name("type")
    return type_node is not None and type_node.type in _STRUCTURED_TYPES


def _receiver_type(node: Node) -> str | None:
    if node.type != "method_declaration":
        return None
    match = _RECEIVER.search(node_text(node.child_by_field_name("receiver")))
    return match.group(1) if match else None


_RULES = WalkRules(
    type_nodes=frozenset({"type_spec"}),
    function_nodes=frozenset({"function_declaration", "method_declaration"}),
    import_nodes=frozenset({"import_declaration"}),
    parse_import=_parse_imports,
    name_of=default_name,
    accepts_type=_is_struct_or_interface,
    receiver_of=_receiver_type,
)


class GoAdapter(LanguageAdapter):
    """Adaptateur pour le langage Go."""

    language = "go"

    def __init__(self, parser: TreeSitterParser | None = None) -> None:
        super().__init__()
        self._parser = parser or TreeSitterParser()

    def is_available(self) -> bool:
        return self._parser.is_available(self.language)

    def extract_structure(self, source: str, path: str) -> FileStructure:
        return extract_with_rules(self._parser, self.language, self.language, _RULES, source, path)
