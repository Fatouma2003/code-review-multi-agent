"""Adaptateur Java : classes, méthodes et imports via Tree-sitter."""

from __future__ import annotations

from tree_sitter import Node

from src.core.models import CodeSymbol, FileStructure, ImportStatement, SymbolKind
from src.language_engine.ast_helpers import MAX_RAW_LENGTH, append_symbol, node_text
from src.language_engine.base_adapter import LanguageAdapter
from src.language_engine.parser import TreeSitterParser

# Interfaces, enums et records sont classés comme CLASS (SymbolKind n'a pas de catégorie dédiée).
_TYPE_DECLARATIONS = frozenset(
    {"class_declaration", "interface_declaration", "enum_declaration", "record_declaration"}
)
_METHOD_DECLARATIONS = frozenset(
    {"method_declaration", "constructor_declaration", "compact_constructor_declaration"}
)


def _parse_import(node: Node) -> ImportStatement | None:
    """`import a.b.C;`, `import a.b.*;`, `import static a.B.m;`, `import static a.B.*;`.

    Convention : `module` est le paquet (ou la classe pour un import statique),
    `names` contient l'élément importé ou "*".
    """
    path_node = next(
        (child for child in node.children if child.type in {"scoped_identifier", "identifier"}),
        None,
    )
    path = "".join(node_text(path_node).split())
    if not path:
        return None

    wildcard = any(child.type == "asterisk" for child in node.children)
    if path.endswith(".*"):
        path, wildcard = path[:-2], True

    if wildcard:
        module, names = path, ["*"]
    elif "." in path:
        module, _, last = path.rpartition(".")
        names = [last]
    else:
        module, names = path, []

    return ImportStatement(
        module=module,
        line=node.start_point.row + 1,
        names=names,
        is_relative=False,
        raw=node_text(node)[:MAX_RAW_LENGTH],
    )


class JavaAdapter(LanguageAdapter):
    """Adaptateur pour le langage Java."""

    language = "java"

    def __init__(self, parser: TreeSitterParser | None = None) -> None:
        super().__init__()
        self._parser = parser or TreeSitterParser()

    def is_available(self) -> bool:
        return self._parser.is_available(self.language)

    def extract_structure(self, source: str, path: str) -> FileStructure:
        tree = self._parser.parse(source, self.language)
        symbols: list[CodeSymbol] = []
        imports: list[ImportStatement] = []

        # Parcours itératif (code non fiable). Chaque élément porte le type englobant.
        stack: list[tuple[Node, str | None]] = [(tree.root_node, None)]
        while stack:
            node, enclosing_type = stack.pop()
            child_type = enclosing_type

            if node.type in _TYPE_DECLARATIONS:
                name = append_symbol(symbols, node, SymbolKind.CLASS, enclosing_type)
                child_type = name or enclosing_type
            elif node.type in _METHOD_DECLARATIONS:
                kind = SymbolKind.METHOD if enclosing_type else SymbolKind.FUNCTION
                append_symbol(symbols, node, kind, enclosing_type)
            elif node.type == "import_declaration":
                item = _parse_import(node)
                if item is not None:
                    imports.append(item)
                continue

            stack.extend((child, child_type) for child in reversed(node.children))

        return FileStructure(
            path=path,
            language=self.language,
            symbols=symbols,
            imports=imports,
            has_syntax_errors=tree.root_node.has_error,
        )