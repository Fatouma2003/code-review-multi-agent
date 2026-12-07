"""Adaptateur Rust : structs, enums, traits, fonctions, `use` et `mod` via Tree-sitter."""

from __future__ import annotations

import re

from tree_sitter import Node

from src.core.models import FileStructure, ImportStatement
from src.language_engine.ast_helpers import node_text
from src.language_engine.base_adapter import LanguageAdapter
from src.language_engine.parser import TreeSitterParser
from src.language_engine.tree_walker import WalkRules, default_name, extract_with_rules, make_import

_USE_PREFIX = re.compile(r"^\s*(?:pub(?:\s*\([^)]*\))?\s+)?use\s+")
_AS_ALIAS = re.compile(r"\s+as\s+")
_LOCAL_ROOTS = frozenset({"crate", "self", "super"})
_GENERICS = re.compile(r"<[^<>]*>")


def _split_top_level(text: str) -> list[str]:
    """Découpe sur les virgules hors accolades imbriquées."""
    parts, depth, current = [], 0, []
    for char in text:
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
        if char == "," and depth == 0:
            parts.append("".join(current))
            current = []
        else:
            current.append(char)
    parts.append("".join(current))
    return [part.strip() for part in parts if part.strip()]


def _is_local(module: str) -> bool:
    return module.split("::")[0] in _LOCAL_ROOTS


def _parse_use(node: Node) -> list[ImportStatement]:
    """`use a::b::C;`, `use a::{B, C};`, `use a::*;`, `use a::b as c;`."""
    text = _USE_PREFIX.sub("", node_text(node)).strip().rstrip(";").strip()
    if "{" in text:
        prefix, _, rest = text.partition("{")
        module = prefix.strip().rstrip(":").strip()
        names = [
            _AS_ALIAS.split(part)[0].strip() for part in _split_top_level(rest.rsplit("}", 1)[0])
        ]
        return [make_import(module, node, [n for n in names if n], is_relative=_is_local(module))]

    path = _AS_ALIAS.split(text)[0].strip()
    if path.endswith("::*"):
        module, names = path[:-3], ["*"]
    elif "::" in path:
        module, _, last = path.rpartition("::")
        names = [last]
    else:
        module, names = path, []
    return [make_import(module, node, names, is_relative=_is_local(module))]


def _parse_import(node: Node) -> list[ImportStatement]:
    if node.type == "use_declaration":
        return _parse_use(node)
    # `mod config;` (sans corps) déclare une dépendance vers le fichier du sous-module.
    if node.child_by_field_name("body") is not None:
        return []
    name = default_name(node)
    return [make_import(name, node, is_relative=True)] if name else []


def _impl_type(node: Node) -> str:
    """Type visé par un bloc `impl` (`impl<T> Trait for Foo<T>` -> `Foo`)."""
    return _GENERICS.sub("", node_text(node.child_by_field_name("type"))).strip()


_RULES = WalkRules(
    type_nodes=frozenset({"struct_item", "enum_item", "trait_item", "union_item"}),
    function_nodes=frozenset({"function_item"}),
    import_nodes=frozenset({"use_declaration", "mod_item"}),
    scope_nodes=frozenset({"impl_item"}),
    parse_import=_parse_import,
    scope_name_of=_impl_type,
)


class RustAdapter(LanguageAdapter):
    """Adaptateur pour le langage Rust."""

    language = "rust"

    def __init__(self, parser: TreeSitterParser | None = None) -> None:
        super().__init__()
        self._parser = parser or TreeSitterParser()

    def is_available(self) -> bool:
        return self._parser.is_available(self.language)

    def extract_structure(self, source: str, path: str) -> FileStructure:
        return extract_with_rules(self._parser, self.language, self.language, _RULES, source, path)
