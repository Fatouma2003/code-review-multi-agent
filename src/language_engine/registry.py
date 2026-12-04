"""Registre des adaptateurs de langage."""

from __future__ import annotations

import logging
from collections.abc import Iterable
from dataclasses import dataclass, field

from src.language_engine.adapters.javascript_adapter import JavaScriptAdapter
from src.language_engine.adapters.python_adapter import PythonAdapter
from src.language_engine.adapters.typescript_adapter import TypeScriptAdapter
from src.language_engine.base_adapter import LanguageAdapter

logger = logging.getLogger(__name__)


@dataclass
class AdapterSelection:
    """Résultat de la sélection des adaptateurs pour un ensemble de langages."""

    # langage -> adaptateur prêt à l'emploi
    available: dict[str, LanguageAdapter] = field(default_factory=dict)
    # langages dont l'adaptateur existe mais dont les dépendances manquent
    unavailable: list[str] = field(default_factory=list)
    # langages pour lesquels aucun adaptateur n'est enregistré
    missing: list[str] = field(default_factory=list)


class AdapterRegistry:
    """Associe chaque langage à son adaptateur."""

    def __init__(self) -> None:
        self._adapters: dict[str, LanguageAdapter] = {}

    def register(self, adapter: LanguageAdapter) -> None:
        """Enregistre un adaptateur. Un langage ne peut avoir qu'un seul adaptateur."""
        if adapter.language in self._adapters:
            raise ValueError(f"Un adaptateur est déjà enregistré pour '{adapter.language}'")
        self._adapters[adapter.language] = adapter

    def get(self, language: str) -> LanguageAdapter | None:
        """Retourne l'adaptateur d'un langage, ou None s'il n'existe pas."""
        return self._adapters.get(language)

    @property
    def registered_languages(self) -> list[str]:
        return sorted(self._adapters)

    def resolve(self, languages: Iterable[str]) -> AdapterSelection:
        """Sépare les langages demandés en disponibles, indisponibles et sans adaptateur."""
        selection = AdapterSelection()

        for language in sorted(set(languages)):
            adapter = self._adapters.get(language)
            if adapter is None:
                selection.missing.append(language)
            elif adapter.is_available():
                selection.available[language] = adapter
            else:
                selection.unavailable.append(language)

        if selection.missing:
            logger.warning("Aucun adaptateur pour : %s", selection.missing)
        if selection.unavailable:
            logger.warning(
                "Adaptateurs indisponibles (dépendances absentes) : %s", selection.unavailable
            )
        return selection


def build_default_registry() -> AdapterRegistry:
    """Registre contenant tous les adaptateurs disponibles dans le projet."""
    registry = AdapterRegistry()
    registry.register(PythonAdapter())
    registry.register(JavaScriptAdapter())
    registry.register(TypeScriptAdapter())
    return registry