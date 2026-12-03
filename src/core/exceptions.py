"""Exceptions métier du projet."""


class GrammarNotAvailableError(Exception):
    """Aucune grammaire Tree-sitter utilisable pour le langage demandé."""