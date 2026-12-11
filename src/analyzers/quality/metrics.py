"""Métriques syntaxiques multi-langages construites à partir de Tree-sitter."""

from __future__ import annotations

from collections.abc import Iterable

from tree_sitter import Node

from src.language_engine.ast_helpers import line_range, node_text

FUNCTION_NODES: dict[str, frozenset[str]] = {
    "python": frozenset({"function_definition"}),
    "javascript": frozenset(
        {
            "function_declaration",
            "generator_function_declaration",
            "function_expression",
            "arrow_function",
            "method_definition",
        }
    ),
    "typescript": frozenset(
        {
            "function_declaration",
            "generator_function_declaration",
            "function_expression",
            "arrow_function",
            "method_definition",
        }
    ),
    "tsx": frozenset(
        {
            "function_declaration",
            "generator_function_declaration",
            "function_expression",
            "arrow_function",
            "method_definition",
        }
    ),
    "java": frozenset(
        {
            "method_declaration",
            "constructor_declaration",
            "compact_constructor_declaration",
            "lambda_expression",
        }
    ),
    "c": frozenset({"function_definition"}),
    "cpp": frozenset({"function_definition", "lambda_expression"}),
    "csharp": frozenset(
        {
            "method_declaration",
            "constructor_declaration",
            "local_function_statement",
            "lambda_expression",
            "anonymous_method_expression",
        }
    ),
    "go": frozenset({"function_declaration", "method_declaration", "func_literal"}),
    "php": frozenset(
        {"function_definition", "method_declaration", "anonymous_function", "arrow_function"}
    ),
    "ruby": frozenset({"method", "singleton_method"}),
    "rust": frozenset({"function_item", "closure_expression"}),
}
CLASS_NODES: dict[str, frozenset[str]] = {
    "python": frozenset({"class_definition"}),
    "javascript": frozenset({"class_declaration"}),
    "typescript": frozenset({"class_declaration", "interface_declaration", "enum_declaration"}),
    "tsx": frozenset({"class_declaration", "interface_declaration", "enum_declaration"}),
    "java": frozenset(
        {"class_declaration", "interface_declaration", "enum_declaration", "record_declaration"}
    ),
    "c": frozenset({"struct_specifier", "union_specifier"}),
    "cpp": frozenset({"class_specifier", "struct_specifier"}),
    "csharp": frozenset(
        {
            "class_declaration",
            "struct_declaration",
            "interface_declaration",
            "enum_declaration",
            "record_declaration",
        }
    ),
    "go": frozenset({"type_declaration"}),
    "php": frozenset(
        {"class_declaration", "interface_declaration", "trait_declaration", "enum_declaration"}
    ),
    "ruby": frozenset({"class", "module"}),
    "rust": frozenset({"struct_item", "enum_item", "trait_item", "impl_item"}),
}
BRANCH_NODES = frozenset(
    {
        "if_statement",
        "if_expression",
        "elif_clause",
        "for_statement",
        "for_expression",
        "while_statement",
        "while_expression",
        "except_clause",
        "catch_clause",
        "conditional_expression",
        "ternary_expression",
        "case_clause",
        "switch_case",
        "match_arm",
        "when_clause",
        "rescue_modifier",
        "unless_modifier",
    }
)


def iter_nodes(root: Node) -> Iterable[Node]:
    """Parcours itératif, sans récursion Python."""
    stack = [root]
    while stack:
        current = stack.pop()
        yield current
        stack.extend(reversed(current.children))


def node_name(node: Node) -> str:
    name = node.child_by_field_name("name")
    value = node_text(name).strip() if name is not None else ""
    return value or f"<anonymous@{node.start_point.row + 1}>"


def function_complexity(node: Node, function_types: frozenset[str]) -> int:
    """Complexité cyclomatique approximative : 1 + décisions syntaxiques."""
    complexity = 1
    stack = list(reversed(node.children))
    while stack:
        current = stack.pop()
        if current.type in function_types:  # une fonction imbriquée est mesurée séparément
            continue
        if current.type in BRANCH_NODES:
            complexity += 1
        elif current.type in {"binary_expression", "boolean_operator"}:
            text = node_text(current)
            if any(op in text for op in ("&&", "||", " and ", " or ")):
                complexity += 1
        stack.extend(reversed(current.children))
    return complexity


def extract_declarations(root: Node, language: str):
    """Retourne fonctions (nom,début,fin,complexité) et types (nom,début,fin)."""
    function_types = FUNCTION_NODES.get(language, frozenset())
    class_types = CLASS_NODES.get(language, frozenset())
    functions, classes = [], []
    for node in iter_nodes(root):
        start, end = line_range(node)
        if node.type in function_types:
            functions.append(
                (node_name(node), start, end, function_complexity(node, function_types))
            )
        if node.type in class_types:
            classes.append((node_name(node), start, end))
    return functions, classes
