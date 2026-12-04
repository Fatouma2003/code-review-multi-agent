"""Adaptateur Python : extrait fonctions, classes, méthodes et imports via Tree-sitter."""

from __future__ import annotations

from tree_sitter import Node

from src.core.models import CodeSymbol, FileStructure, ImportStatement, SymbolKind
from src.language_engine.ast_helpers import MAX_RAW_LENGTH, append_symbol, node_text
from src.language_engine.base_adapter import LanguageAdapter
from src.language_engine.parser import TreeSitterParser


def _imported_name(node: Node) -> str:
    """Nom importé : gère `x` et `x as y` (on garde le nom d'origine)."""
    target = node.child_by_field_name("name") if node.type == "aliased_import" else node
    return node_text(target)


def _parse_import(node: Node) -> list[ImportStatement]:
    """`import a.b, c as d` -> un ImportStatement par module."""
    raw = node_text(node)[:MAX_RAW_LENGTH]
    line = node.start_point.row + 1
    imports = []
    for child in node.children_by_field_name("name"):
        module = _imported_name(child)
        if module:
            imports.append(ImportStatement(module=module, line=line, raw=raw))
    return imports


def _parse_import_from(node: Node) -> ImportStatement:
    """`from a.b import c, d as e` / `from . import x` / `from m import *`."""
    module_node = node.child_by_field_name("module_name")
    names = [_imported_name(child) for child in node.children_by_field_name("name")]
    if any(child.type == "wildcard_import" for child in node.children):
        names.append("*")
    return ImportStatement(
        module=node_text(module_node),
        line=node.start_point.row + 1,
        names=[name for name in names if name],
        is_relative=module_node is not None and module_node.type == "relative_import",
        raw=node_text(node)[:MAX_RAW_LENGTH],
    )


class PythonAdapter(LanguageAdapter):
    """Adaptateur pour le langage Python."""

    language = "python"

    def __init__(self, parser: TreeSitterParser | None = None) -> None:
        super().__init__()
        self._parser = parser or TreeSitterParser()

    def is_available(self) -> bool:
        return self._parser.is_available(self.language)

    def extract_structure(self, source: str, path: str) -> FileStructure:
        """Extrait symboles et imports. Lève GrammarNotAvailableError si la grammaire manque
        (le registre filtre normalement ce cas via `is_available`).
        """
        tree = self._parser.parse(source, self.language)
        symbols: list[CodeSymbol] = []
        imports: list[ImportStatement] = []

        # Parcours itératif (sans récursion) : robuste face à du code très imbriqué.
        # Chaque élément de la pile porte le nom de la classe qui contient directement le nœud.
        stack: list[tuple[Node, str | None]] = [(tree.root_node, None)]
        while stack:
            node, enclosing_class = stack.pop()
            child_class = enclosing_class

            if node.type == "function_definition":
                kind = SymbolKind.METHOD if enclosing_class else SymbolKind.FUNCTION
                append_symbol(symbols, node, kind, enclosing_class)
                child_class = None  # une fonction imbriquée dans une méthode n'est pas une méthode
            elif node.type == "class_definition":
                child_class = append_symbol(symbols, node, SymbolKind.CLASS, None) or None
            elif node.type == "import_statement":
                imports.extend(_parse_import(node))
                continue
            elif node.type == "import_from_statement":
                imports.append(_parse_import_from(node))
                continue

            stack.extend((child, child_class) for child in reversed(node.children))

        return FileStructure(
            path=path,
            language=self.language,
            symbols=symbols,
            imports=imports,
            has_syntax_errors=tree.root_node.has_error,
        )