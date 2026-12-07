"""Fonctions communes aux adaptateurs C et C++ (déclarateurs, #include)."""

from __future__ import annotations

import re

from tree_sitter import Node

from src.core.models import ImportStatement
from src.language_engine.ast_helpers import node_text
from src.language_engine.tree_walker import make_import

_NAME_TYPES = frozenset(
    {"identifier", "field_identifier", "qualified_identifier", "destructor_name", "operator_name"}
)
_TEMPLATE_ARGS = re.compile(r"<[^<>]*>")


def strip_templates(text: str) -> str:
    """Retire les arguments de template (`Foo<T>` -> `Foo`), y compris imbriqués."""
    previous = None
    while previous != text:
        previous, text = text, _TEMPLATE_ARGS.sub("", text)
    return text.strip()


def _declarator_name_node(node: Node) -> Node | None:
    """Descend la chaîne de déclarateurs (pointeurs, références, fonction) jusqu'au nom."""
    current = node.child_by_field_name("declarator")
    while current is not None and current.type not in _NAME_TYPES:
        nxt = current.child_by_field_name("declarator")
        if nxt is None:
            nxt = next(
                (
                    child
                    for child in current.named_children
                    if child.type.endswith("declarator") or child.type in _NAME_TYPES
                ),
                None,
            )
        current = nxt
    return current


def _qualified_parts(node: Node) -> list[str]:
    return [part.strip() for part in strip_templates(node_text(node)).split("::") if part.strip()]


def function_name(node: Node) -> str:
    """Nom d'une définition de fonction (`Foo::bar` -> `bar`)."""
    name_node = _declarator_name_node(node)
    parts = _qualified_parts(name_node) if name_node is not None else []
    return parts[-1] if parts else ""


def function_receiver(node: Node) -> str | None:
    """Classe d'une méthode définie hors classe (`Foo::bar` -> `Foo`)."""
    name_node = _declarator_name_node(node)
    parts = _qualified_parts(name_node) if name_node is not None else []
    return parts[-2] if len(parts) > 1 else None


def type_name(node: Node) -> str:
    return strip_templates(node_text(node.child_by_field_name("name")))


def has_body(node: Node) -> bool:
    """Vrai pour une définition (avec corps), faux pour une simple déclaration anticipée."""
    return node.child_by_field_name("body") is not None


def parse_include(node: Node) -> list[ImportStatement]:
    """`#include <x.h>` (système) et `#include "x.h"` (local, considéré relatif)."""
    text = node_text(node.child_by_field_name("path")).strip()
    if len(text) < 3:
        return []
    if text[0] == "<" and text[-1] == ">":
        return [make_import(text[1:-1], node)]
    if text[0] == '"' and text[-1] == '"':
        return [make_import(text[1:-1], node, is_relative=True)]
    return []
