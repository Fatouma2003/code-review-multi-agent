"""Adaptateur C++ : classes, fonctions, méthodes et #include via Tree-sitter."""

from __future__ import annotations

from src.core.models import FileStructure
from src.language_engine.adapters.c_common import (
    function_name,
    function_receiver,
    has_body,
    parse_include,
    type_name,
)
from src.language_engine.base_adapter import LanguageAdapter
from src.language_engine.parser import TreeSitterParser
from src.language_engine.tree_walker import WalkRules, extract_with_rules

_RULES = WalkRules(
    type_nodes=frozenset({"class_specifier", "struct_specifier", "union_specifier"}),
    function_nodes=frozenset({"function_definition"}),
    import_nodes=frozenset({"preproc_include"}),
    parse_import=parse_include,
    name_of=lambda node: (
        function_name(node) if node.type == "function_definition" else type_name(node)
    ),
    accepts_type=has_body,
    receiver_of=function_receiver,
)


class CppAdapter(LanguageAdapter):
    """Adaptateur pour le langage C++."""

    language = "cpp"

    def __init__(self, parser: TreeSitterParser | None = None) -> None:
        super().__init__()
        self._parser = parser or TreeSitterParser()

    def is_available(self) -> bool:
        return self._parser.is_available(self.language)

    def extract_structure(self, source: str, path: str) -> FileStructure:
        return extract_with_rules(self._parser, self.language, self.language, _RULES, source, path)
