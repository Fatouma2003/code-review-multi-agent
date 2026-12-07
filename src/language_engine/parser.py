"""Parseur Tree-sitter générique, partagé par les adaptateurs de langage."""

from __future__ import annotations

import importlib
import logging

from tree_sitter import Language, Parser, Tree

from src.core.exceptions import GrammarNotAvailableError

logger = logging.getLogger(__name__)

# langage -> (module Python de la grammaire, fonction retournant la grammaire).
# Valeurs codées ici (configuration de confiance), jamais fournies par un dépôt analysé.
# La grammaire Java sera ajoutée à l'étape 2.7.
GRAMMAR_SOURCES: dict[str, tuple[str, str]] = {
    "python": ("tree_sitter_python", "language"),
    "javascript": ("tree_sitter_javascript", "language"),
    "typescript": ("tree_sitter_typescript", "language_typescript"),
    "tsx": ("tree_sitter_typescript", "language_tsx"),
    "java": ("tree_sitter_java", "language"),
    "c": ("tree_sitter_c", "language"),
    "cpp": ("tree_sitter_cpp", "language"),
    "csharp": ("tree_sitter_c_sharp", "language"),
    "go": ("tree_sitter_go", "language"),
    "php": ("tree_sitter_php", "language_php"),
    "ruby": ("tree_sitter_ruby", "language"),
    "rust": ("tree_sitter_rust", "language"),
}


class TreeSitterParser:
    """Charge les grammaires à la demande et parse du code source."""

    def __init__(self, grammar_sources: dict[str, tuple[str, str]] | None = None) -> None:
        self._sources = dict(GRAMMAR_SOURCES if grammar_sources is None else grammar_sources)
        self._parsers: dict[str, Parser] = {}

    def is_available(self, language: str) -> bool:
        """Indique si la grammaire du langage est installée et chargeable."""
        try:
            self._get_parser(language)
        except GrammarNotAvailableError:
            return False
        return True

    def parse(self, source: str, language: str) -> Tree:
        """Parse un code source. Une syntaxe invalide ne lève pas d'exception :
        l'arbre retourné expose `root_node.has_error`.
        """
        parser = self._get_parser(language)
        return parser.parse(source.encode("utf-8"))

    def _get_parser(self, language: str) -> Parser:
        if language in self._parsers:
            return self._parsers[language]

        if language not in self._sources:
            raise GrammarNotAvailableError(f"Aucune grammaire configurée pour '{language}'")

        module_name, function_name = self._sources[language]
        try:
            module = importlib.import_module(module_name)
            grammar = Language(getattr(module, function_name)())
        except (ImportError, AttributeError) as exc:
            raise GrammarNotAvailableError(
                f"Grammaire '{module_name}' indisponible pour '{language}'"
            ) from exc

        parser = Parser(grammar)
        self._parsers[language] = parser
        return parser