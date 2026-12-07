"""Parcours générique d'un arbre Tree-sitter piloté par des règles déclaratives.

Chaque adaptateur de langage décrit *quels* types de nœuds sont des classes, des fonctions ou
des imports (WalkRules) ; ce module fournit le parcours commun (itératif, sans récursion).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from tree_sitter import Node

from src.core.models import CodeSymbol, FileStructure, ImportStatement, SymbolKind
from src.language_engine.ast_helpers import line_range, node_text
from src.language_engine.parser import TreeSitterParser


def default_name(node: Node) -> str:
    """Nom d'un nœud via son champ `name`."""
    return node_text(node.child_by_field_name("name"))


def _no_imports(_node: Node) -> list[ImportStatement]:
    return []


def _always(_node: Node) -> bool:
    return True


def _no_receiver(_node: Node) -> str | None:
    return None


def _no_scope(_node: Node) -> str:
    return ""


@dataclass(frozen=True)
class WalkRules:
    """Description déclarative de la structure d'un langage."""

    type_nodes: frozenset[str] = frozenset()  # classes, structs, interfaces, modules...
    function_nodes: frozenset[str] = frozenset()  # FUNCTION hors type, METHOD dans un type
    import_nodes: frozenset[str] = frozenset()
    scope_nodes: frozenset[str] = frozenset()  # blocs donnant un type englobant sans symbole
    parse_import: Callable[[Node], list[ImportStatement]] = field(default=_no_imports)
    name_of: Callable[[Node], str] = field(default=default_name)
    accepts_type: Callable[[Node], bool] = field(default=_always)
    receiver_of: Callable[[Node], str | None] = field(default=_no_receiver)
    scope_name_of: Callable[[Node], str] = field(default=_no_scope)


def _symbol(node: Node, name: str, kind: SymbolKind, parent: str | None) -> CodeSymbol:
    start, end = line_range(node)
    return CodeSymbol(name=name, kind=kind, start_line=start, end_line=end, parent=parent)


def extract_with_rules(
    parser: TreeSitterParser,
    grammar: str,
    language: str,
    rules: WalkRules,
    source: str,
    path: str,
) -> FileStructure:
    """Extrait symboles et imports d'un fichier selon les règles du langage."""
    tree = parser.parse(source, grammar)
    symbols: list[CodeSymbol] = []
    imports: list[ImportStatement] = []

    # Pile (nœud, type englobant) : parcours itératif, robuste face au code très imbriqué.
    stack: list[tuple[Node, str | None]] = [(tree.root_node, None)]
    while stack:
        node, enclosing = stack.pop()
        child_enclosing = enclosing
        kind = node.type

        if kind in rules.import_nodes:
            found = rules.parse_import(node)
            if found:
                imports.extend(found)
                continue
        elif kind in rules.type_nodes:
            name = rules.name_of(node)
            if name and rules.accepts_type(node):
                symbols.append(_symbol(node, name, SymbolKind.CLASS, enclosing))
                child_enclosing = name
        elif kind in rules.function_nodes:
            name = rules.name_of(node)
            if name:
                parent = rules.receiver_of(node) or enclosing
                symbol_kind = SymbolKind.METHOD if parent else SymbolKind.FUNCTION
                symbols.append(_symbol(node, name, symbol_kind, parent))
            child_enclosing = None  # une fonction imbriquée n'est pas une méthode
        elif kind in rules.scope_nodes:
            child_enclosing = rules.scope_name_of(node) or enclosing

        stack.extend((child, child_enclosing) for child in reversed(node.children))

    return FileStructure(
        path=path,
        language=language,
        symbols=symbols,
        imports=imports,
        has_syntax_errors=tree.root_node.has_error,
    )


def make_import(
    module: str,
    node: Node,
    names: list[str] | None = None,
    *,
    is_relative: bool = False,
    max_raw: int = 300,
) -> ImportStatement:
    """Fabrique un ImportStatement avec une preuve brute plafonnée."""
    return ImportStatement(
        module=module,
        line=node.start_point.row + 1,
        names=names or [],
        is_relative=is_relative,
        raw=node_text(node).strip()[:max_raw],
    )


def descendants(node: Node, types: frozenset[str]) -> list[Node]:
    """Descendants (ordre du document) dont le type est dans `types`, sans récursion."""
    found: list[Node] = []
    stack = list(reversed(node.children))
    while stack:
        current = stack.pop()
        if current.type in types:
            found.append(current)
        else:
            stack.extend(reversed(current.children))
    return found
