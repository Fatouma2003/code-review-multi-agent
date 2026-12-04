"""Adaptateur Python : extrait fonctions, classes, méthodes et imports via Tree-sitter."""

from __future__ import annotations

from tree_sitter import Node

from src.core.models import CodeSymbol, FileStructure, ImportStatement, SymbolKind
from src.language_engine.base_adapter import LanguageAdapter
from src.language_engine.parser import TreeSitterParser

# Limite la taille du texte brut conservé comme preuve (le code analysé est non fiable).
_MAX_RAW_LENGTH = 300


def _text(node: Node | None) -> str:
    """Texte d'un nœud (Tree-sitter fournit des octets UTF-8)."""
    if node is None or node.text is None:
        return ""
    return node.text.decode("utf-8", errors="replace")


def _line_range(node: Node) -> tuple[int, int]:
    """Lignes de début et de fin (à partir de 1) d'un nœud."""
    start_row = node.start_point.row
    end_row = node.end_point.row
    # Si le nœud se termine en colonne 0, la dernière ligne utile est la précédente.
    if node.end_point.column == 0 and end_row > start_row:
        end_row -= 1
    return start_row + 1, end_row + 1


def _imported_name(node: Node) -> str:
    """Nom importé : gère `x` et `x as y` (on garde le nom d'origine)."""
    target = node.child_by_field_name("name") if node.type == "aliased_import" else node
    return _text(target)


def _append_symbol(
    symbols: list[CodeSymbol], node: Node, kind: SymbolKind, parent: str | None
) -> str:
    """Ajoute un symbole et retourne son nom ('' si le nom est introuvable)."""
    name = _text(node.child_by_field_name("name"))
    if name:
        start, end = _line_range(node)
        symbols.append(
            CodeSymbol(name=name, kind=kind, start_line=start, end_line=end, parent=parent)
        )
    return name


def _parse_import(node: Node) -> list[ImportStatement]:
    """`import a.b, c as d` -> un ImportStatement par module."""
    raw = _text(node)[:_MAX_RAW_LENGTH]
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
        module=_text(module_node),
        line=node.start_point.row + 1,
        names=[name for name in names if name],
        is_relative=module_node is not None and module_node.type == "relative_import",
        raw=_text(node)[:_MAX_RAW_LENGTH],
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
                _append_symbol(symbols, node, kind, enclosing_class)
                child_class = None  # une fonction imbriquée dans une méthode n'est pas une méthode
            elif node.type == "class_definition":
                child_class = _append_symbol(symbols, node, SymbolKind.CLASS, None) or None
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