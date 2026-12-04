"""Adaptateur JavaScript : classes, fonctions, méthodes et dépendances via Tree-sitter."""

from __future__ import annotations

from typing import ClassVar

from tree_sitter import Node

from src.core.models import CodeSymbol, FileStructure, ImportStatement, SymbolKind
from src.language_engine.ast_helpers import (
    MAX_RAW_LENGTH,
    append_symbol,
    node_text,
    string_literal_value,
)
from src.language_engine.base_adapter import LanguageAdapter
from src.language_engine.parser import TreeSitterParser

# Types de valeurs qui font d'une déclaration `const x = ...` une fonction.
# ("function" est l'ancien nom de "function_expression" selon la version de la grammaire.)
_FUNCTION_VALUE_TYPES = frozenset(
    {"arrow_function", "function_expression", "function", "generator_function"}
)


def _is_function_variable(node: Node) -> bool:
    """Vrai pour `const f = () => ...` ou `const f = function () {...}`."""
    name = node.child_by_field_name("name")
    value = node.child_by_field_name("value")
    return (
        name is not None
        and name.type == "identifier"
        and value is not None
        and value.type in _FUNCTION_VALUE_TYPES
    )


def _make_import(module: str, node: Node, names: list[str]) -> ImportStatement:
    return ImportStatement(
        module=module,
        line=node.start_point.row + 1,
        names=names,
        is_relative=module.startswith("."),
        raw=node_text(node)[:MAX_RAW_LENGTH],
    )


def _import_names(clause: Node | None) -> list[str]:
    """Noms importés : 'default', '*' (namespace) ou noms d'origine des imports nommés."""
    if clause is None:
        return []
    names: list[str] = []
    for child in clause.children:
        if child.type == "identifier":
            names.append("default")
        elif child.type == "namespace_import":
            names.append("*")
        elif child.type == "named_imports":
            for spec in child.named_children:
                if spec.type == "import_specifier":
                    name = node_text(spec.child_by_field_name("name"))
                    if name:
                        names.append(name)
    return names


def _parse_import_statement(node: Node) -> ImportStatement | None:
    """`import x from 'm'`, `import {a} from 'm'`, `import * as n from 'm'`, `import 'm'`."""
    module = string_literal_value(node.child_by_field_name("source"))
    if not module:
        return None
    clause = next((c for c in node.children if c.type == "import_clause"), None)
    return _make_import(module, node, _import_names(clause))


def _parse_reexport(node: Node) -> ImportStatement | None:
    """`export {a} from 'm'` et `export * from 'm'` : ce sont aussi des dépendances."""
    module = string_literal_value(node.child_by_field_name("source"))
    if not module:
        return None
    names: list[str] = []
    for child in node.children:
        if child.type in {"*", "namespace_export"}:
            names.append("*")
        elif child.type == "export_clause":
            names.extend(
                node_text(spec.child_by_field_name("name"))
                for spec in child.named_children
                if spec.type == "export_specifier"
            )
    return _make_import(module, node, [name for name in names if name])


def _parse_call_import(node: Node) -> ImportStatement | None:
    """`require('m')` et `import('m')` avec chaîne littérale (chemins dynamiques ignorés)."""
    function = node.child_by_field_name("function")
    if function is None:
        return None
    is_require = function.type == "identifier" and node_text(function) == "require"
    if not (is_require or function.type == "import"):
        return None
    arguments = node.child_by_field_name("arguments")
    if arguments is None or not arguments.named_children:
        return None
    module = string_literal_value(arguments.named_children[0])
    return _make_import(module, node, []) if module else None


def _add_if_found(imports: list[ImportStatement], item: ImportStatement | None) -> None:
    if item is not None:
        imports.append(item)


class JavaScriptAdapter(LanguageAdapter):
    """Adaptateur pour JavaScript (la grammaire gère aussi le JSX)."""

    language = "javascript"

    _FUNCTION_TYPES: ClassVar[frozenset[str]] = frozenset(
        {"function_declaration", "generator_function_declaration"}
    )
    _CLASS_TYPES: ClassVar[frozenset[str]] = frozenset({"class_declaration"})

    def __init__(self, parser: TreeSitterParser | None = None) -> None:
        super().__init__()
        self._parser = parser or TreeSitterParser()

    def is_available(self) -> bool:
        return self._parser.is_available(self.language)

    def _grammar_for(self, path: str) -> str:
        """Grammaire à utiliser pour ce fichier (surchargée par TypeScript pour les .tsx)."""
        return self.language

    def extract_structure(self, source: str, path: str) -> FileStructure:
        tree = self._parser.parse(source, self._grammar_for(path))
        symbols: list[CodeSymbol] = []
        imports: list[ImportStatement] = []

        # Parcours itératif : robuste face à du code très imbriqué (code non fiable).
        stack: list[tuple[Node, str | None]] = [(tree.root_node, None)]
        while stack:
            node, enclosing_class = stack.pop()
            child_class, descend = self._visit(node, enclosing_class, symbols, imports)
            if descend:
                stack.extend((child, child_class) for child in reversed(node.children))

        return FileStructure(
            path=path,
            language=self.language,
            symbols=symbols,
            imports=imports,
            has_syntax_errors=tree.root_node.has_error,
        )

    def _visit(
        self,
        node: Node,
        enclosing_class: str | None,
        symbols: list[CodeSymbol],
        imports: list[ImportStatement],
    ) -> tuple[str | None, bool]:
        """Traite un nœud. Retourne (classe englobante pour les enfants, faut-il descendre)."""
        kind = node.type
        if kind in self._FUNCTION_TYPES:
            append_symbol(symbols, node, SymbolKind.FUNCTION, None)
            return None, True
        if kind == "method_definition":
            # Hors d'une classe (ex. méthode d'un objet littéral), c'est une simple fonction.
            symbol_kind = SymbolKind.METHOD if enclosing_class else SymbolKind.FUNCTION
            append_symbol(symbols, node, symbol_kind, enclosing_class)
            return None, True
        if kind in self._CLASS_TYPES:
            return append_symbol(symbols, node, SymbolKind.CLASS, None) or None, True
        if kind == "variable_declarator":
            if _is_function_variable(node):
                append_symbol(symbols, node, SymbolKind.FUNCTION, None)
            return enclosing_class, True
        if kind == "import_statement":
            _add_if_found(imports, _parse_import_statement(node))
            return enclosing_class, False
        if kind == "export_statement" and node.child_by_field_name("source") is not None:
            _add_if_found(imports, _parse_reexport(node))
            return enclosing_class, False
        if kind == "call_expression":
            _add_if_found(imports, _parse_call_import(node))
        return enclosing_class, True