"""Fonctions utilitaires communes aux adaptateurs Tree-sitter."""

from __future__ import annotations

from tree_sitter import Node

from src.core.models import CodeSymbol, SymbolKind

# Limite la taille du texte brut conservé comme preuve (le code analysé est non fiable).
MAX_RAW_LENGTH = 300


def node_text(node: Node | None) -> str:
    """Texte d'un nœud (Tree-sitter fournit des octets UTF-8)."""
    if node is None or node.text is None:
        return ""
    return node.text.decode("utf-8", errors="replace")


def line_range(node: Node) -> tuple[int, int]:
    """Lignes de début et de fin (à partir de 1) d'un nœud."""
    start_row = node.start_point.row
    end_row = node.end_point.row
    # Si le nœud se termine en colonne 0, la dernière ligne utile est la précédente.
    if node.end_point.column == 0 and end_row > start_row:
        end_row -= 1
    return start_row + 1, end_row + 1


def string_literal_value(node: Node | None) -> str:
    """Contenu d'un littéral chaîne ('x' ou "x") sans ses guillemets, sinon ''.

    Les chaînes dynamiques (template strings, variables) sont volontairement refusées.
    """
    if node is None or node.type != "string":
        return ""
    text = node_text(node)
    if len(text) >= 2 and text[0] in "'\"" and text[-1] == text[0]:
        return text[1:-1]
    return ""


def append_symbol(
    symbols: list[CodeSymbol], node: Node, kind: SymbolKind, parent: str | None
) -> str:
    """Ajoute un symbole nommé (champ `name` du nœud) et retourne son nom ('' si introuvable)."""
    name = node_text(node.child_by_field_name("name"))
    if name:
        start, end = line_range(node)
        symbols.append(
            CodeSymbol(name=name, kind=kind, start_line=start, end_line=end, parent=parent)
        )
    return name