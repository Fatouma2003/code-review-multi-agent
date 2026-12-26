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


# Nœuds de décision propres à certains langages (ajoutés à BRANCH_NODES). Seuls les nœuds *nommés*
# sont comptés : les mots-clés (jetons anonymes « if », « for »...) portent le même type.
LANGUAGE_BRANCH_NODES: dict[str, frozenset[str]] = {
    "javascript": frozenset({"do_statement", "for_in_statement"}),
    "typescript": frozenset({"do_statement", "for_in_statement"}),
    "tsx": frozenset({"do_statement", "for_in_statement"}),
    "java": frozenset(
        {"enhanced_for_statement", "do_statement", "switch_block_statement_group", "switch_rule"}
    ),
    "c": frozenset({"do_statement", "case_statement"}),
    "cpp": frozenset({"do_statement", "case_statement", "for_range_loop"}),
    "csharp": frozenset(
        {"foreach_statement", "do_statement", "switch_section", "switch_expression_arm"}
    ),
    "go": frozenset({"expression_case", "type_case", "communication_case"}),
    "rust": frozenset({"loop_expression"}),
    "php": frozenset(
        {"foreach_statement", "do_statement", "case_statement", "else_if_clause", "elseif_clause"}
    ),
    "ruby": frozenset(
        {
            "if",
            "elsif",
            "unless",
            "while",
            "until",
            "for",
            "when",
            "rescue",
            "conditional",
            "if_modifier",
            "while_modifier",
            "until_modifier",
        }
    ),
}
BINARY_NODES = frozenset({"binary_expression", "boolean_operator", "binary"})
LOGICAL_OPERATORS = frozenset({"&&", "||", "and", "or", "??"})


def iter_nodes(root: Node) -> Iterable[Node]:
    """Parcours itératif, sans récursion Python."""
    stack = [root]
    while stack:
        current = stack.pop()
        yield current
        stack.extend(reversed(current.children))


_NAME_PARENT_FIELDS = {
    "variable_declarator": "name",
    "pair": "key",
    "assignment_expression": "left",
    "public_field_definition": "name",
    "field_definition": "name",
    "property_definition": "name",
    "assignment": "left",
}


_C_NAME_NODES = frozenset(
    {"identifier", "field_identifier", "qualified_identifier", "operator_name", "destructor_name"}
)


def _c_declarator_name(node: Node) -> str:
    """Nom d'une fonction C/C++ : il se trouve dans la chaîne de déclarateurs, pas dans `name`."""
    current = node.child_by_field_name("declarator")
    for _ in range(12):
        if current is None or current.type in _C_NAME_NODES:
            break
        nxt = current.child_by_field_name("declarator")
        if nxt is None and current.named_children:
            nxt = current.named_children[0]
        current = nxt
    return node_text(current).strip() if current is not None else ""


def node_name(node: Node) -> str:
    """Nom d'une déclaration ; pour une fonction anonyme, nom de la variable/propriété qui la porte."""  # noqa: E501
    name = node.child_by_field_name("name")
    value = node_text(name).strip() if name is not None else ""
    if value:
        return value
    if node.type == "function_definition" and node.child_by_field_name("declarator") is not None:
        value = _c_declarator_name(node)
        if value:
            return value
    parent = node.parent
    if parent is not None:
        field = _NAME_PARENT_FIELDS.get(parent.type)
        holder = parent.child_by_field_name(field) if field else None
        held = node_text(holder).strip() if holder is not None else ""
        if held and len(held) <= 80 and "\n" not in held:
            return held
    return f"<anonymous@{node.start_point.row + 1}>"


def qualified_name(node: Node, container_types: frozenset[str]) -> str:
    """Nom préfixé par les classes/fonctions englobantes (ex. « Service.load »)."""
    parts = [node_name(node)]
    current = node.parent
    while current is not None:
        if current.type in container_types:
            parts.append(node_name(current))
        current = current.parent
    return ".".join(reversed(parts))


def function_complexity(
    node: Node, function_types: frozenset[str], branch_types: frozenset[str] = BRANCH_NODES
) -> int:
    """Complexité cyclomatique approximative : 1 + décisions syntaxiques."""
    complexity = 1
    stack = list(reversed(node.children))
    while stack:
        current = stack.pop()
        if current.type in function_types:  # une fonction imbriquée est mesurée séparément
            continue
        if current.is_named and current.type in branch_types:
            complexity += 1
        elif current.type in BINARY_NODES:
            operator = current.child_by_field_name("operator")
            if operator is not None and operator.type in LOGICAL_OPERATORS:
                complexity += 1
        stack.extend(reversed(current.children))
    return complexity


def extract_declarations(root: Node, language: str):
    """Retourne fonctions (nom qualifié,début,fin,complexité) et types (nom,début,fin)."""
    function_types = FUNCTION_NODES.get(language, frozenset())
    class_types = CLASS_NODES.get(language, frozenset())
    branch_types = BRANCH_NODES | LANGUAGE_BRANCH_NODES.get(language, frozenset())
    containers = function_types | class_types
    functions, classes = [], []
    for node in iter_nodes(root):
        start, end = line_range(node)
        if node.type in function_types:
            functions.append(
                (
                    qualified_name(node, containers),
                    start,
                    end,
                    function_complexity(node, function_types, branch_types),
                )
            )
        if node.type in class_types:
            classes.append((node_name(node), start, end))
    return functions, classes
