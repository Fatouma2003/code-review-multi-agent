"""Contrat commun à tous les adaptateurs de langage."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import ClassVar

from src.core.models import FileStructure


class LanguageAdapter(ABC):
    """Interface d'un adaptateur de langage.

    Chaque sous-classe doit :
    - définir l'attribut de classe `language` (clé de config/languages.yaml) ;
    - implémenter `extract_structure`.
    """

    language: ClassVar[str] = ""

    def __init__(self) -> None:
        if not self.language:
            raise TypeError(
                f"{type(self).__name__} doit définir l'attribut de classe 'language'"
            )

    def is_available(self) -> bool:
        """Indique si les dépendances de l'adaptateur (ex. grammaire Tree-sitter) sont installées.

        Par défaut True. Les adaptateurs dépendant d'un outil externe surchargent cette méthode,
        afin que le système avertisse explicitement au lieu de planter.
        """
        return True

    @abstractmethod
    def extract_structure(self, source: str, path: str) -> FileStructure:
        """Extrait fonctions, classes et imports d'un code source.

        Args:
            source: contenu du fichier.
            path: chemin du fichier (pour la traçabilité des résultats).

        Returns:
            Une `FileStructure`. En cas de syntaxe invalide, retourner un résultat partiel
            avec `has_syntax_errors=True` plutôt que de lever une exception.
        """