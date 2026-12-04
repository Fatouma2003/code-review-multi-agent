"""Adaptateur TypeScript : réutilise la logique JavaScript avec les nœuds propres à TypeScript."""

from __future__ import annotations

from typing import ClassVar

from src.language_engine.adapters.javascript_adapter import JavaScriptAdapter


class TypeScriptAdapter(JavaScriptAdapter):
    """Adaptateur pour TypeScript (.ts) et TSX (.tsx)."""

    language = "typescript"

    _CLASS_TYPES: ClassVar[frozenset[str]] = frozenset(
        {"class_declaration", "abstract_class_declaration"}
    )

    def _grammar_for(self, path: str) -> str:
        # TSX est un dialecte distinct de TypeScript : il a sa propre grammaire.
        return "tsx" if path.lower().endswith(".tsx") else self.language