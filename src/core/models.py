"""Modèles de données partagés entre le moteur multi-langages et les agents."""

from __future__ import annotations

from enum import StrEnum
from typing import Self

from pydantic import BaseModel, Field, model_validator


class SymbolKind(StrEnum):
    """Type d'élément déclaré dans un fichier source."""

    FUNCTION = "function"
    METHOD = "method"
    CLASS = "class"


class CodeSymbol(BaseModel):
    """Une fonction, méthode ou classe localisée dans un fichier."""

    name: str
    kind: SymbolKind
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)
    # Nom de la classe englobante pour une méthode, sinon None.
    parent: str | None = None

    @model_validator(mode="after")
    def _check_line_order(self) -> Self:
        if self.end_line < self.start_line:
            raise ValueError("end_line doit être supérieur ou égal à start_line")
        return self


class ImportStatement(BaseModel):
    """Une instruction d'import, avec son texte brut comme preuve."""

    module: str
    line: int = Field(ge=1)
    names: list[str] = Field(default_factory=list)
    is_relative: bool = False
    raw: str = ""


class FileStructure(BaseModel):
    """Représentation commune de la structure d'un fichier, quel que soit son langage."""

    path: str
    language: str
    symbols: list[CodeSymbol] = Field(default_factory=list)
    imports: list[ImportStatement] = Field(default_factory=list)
    # True si le parseur a rencontré des erreurs de syntaxe : résultat potentiellement partiel.
    has_syntax_errors: bool = False