"""Construction du graphe de dépendances (NetworkX) d'un état du projet (BASE ou HEAD)."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

import networkx as nx
import yaml

from src.analyzers.dependency.resolver import FileIndex, normalize_path, resolve_import
from src.language_engine.registry import AdapterRegistry

logger = logging.getLogger(__name__)

DEFAULT_LANGUAGES_CONFIG = Path(__file__).resolve().parents[3] / "config" / "languages.yaml"
DEFAULT_MAX_FILE_BYTES = 500 * 1024


def load_extension_map(config_path: Path | None = None) -> dict[str, str]:
    """Table extension -> langage, lue dans config/languages.yaml."""
    path = config_path or DEFAULT_LANGUAGES_CONFIG
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    mapping: dict[str, str] = {}
    for language, spec in (data.get("languages") or {}).items():
        for extension in spec.get("extensions", []):
            mapping[extension.lower()] = language
    # Les langages connus mais non pris en charge doivent être signalés explicitement,
    # et non disparaître silencieusement du graphe.
    for extension, language in (data.get("known_unsupported") or {}).items():
        mapping[extension.lower()] = language
    return mapping


def make_language_resolver(extension_map: Mapping[str, str]) -> Callable[[str], str | None]:
    def language_of(path: str) -> str | None:
        return extension_map.get(PurePosixPath(path).suffix.lower())

    return language_of


@dataclass
class DependencyGraph:
    """Graphe orienté fichier -> fichier, avec les informations nécessaires à la comparaison."""

    graph: nx.DiGraph = field(default_factory=nx.DiGraph)
    languages: dict[str, str] = field(default_factory=dict)  # fichier -> langage
    external: dict[str, dict[str, int]] = field(default_factory=dict)  # fichier -> {module: ligne}
    unsupported: dict[str, list[str]] = field(default_factory=dict)  # langage -> fichiers
    skipped: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def external_modules(self) -> set[str]:
        return {module for modules in self.external.values() for module in modules}


def build_graph(
    files: Mapping[str, str],
    registry: AdapterRegistry,
    language_of: Callable[[str], str | None],
    max_file_bytes: int = DEFAULT_MAX_FILE_BYTES,
) -> DependencyGraph:
    """Construit le graphe d'un état du projet à partir de {chemin: contenu}.

    Les fichiers dont le langage n'est pas pris en charge sont listés dans `unsupported`
    (jamais de résultat inventé) ; les erreurs d'un fichier n'arrêtent pas l'analyse.
    """
    result = DependencyGraph()
    sources = {normalize_path(path): content for path, content in files.items()}
    structures = {}

    for path, source in sorted(sources.items()):
        language = language_of(path)
        if language is None:
            continue  # fichier non source (documentation, configuration...)
        adapter = registry.get(language)
        if adapter is None or not adapter.is_available():
            result.unsupported.setdefault(language, []).append(path)
            continue
        if len(source.encode("utf-8", errors="replace")) > max_file_bytes:
            result.skipped.append(path)
            continue
        try:
            structure = adapter.extract_structure(source, path)
        except Exception as exc:  # frontière : une erreur de parsing ne doit pas tout arrêter
            logger.warning("Analyse impossible pour %s : %s", path, exc)
            result.warnings.append(f"{path} : analyse impossible ({exc})")
            result.skipped.append(path)
            continue
        if structure.has_syntax_errors:
            result.warnings.append(f"{path} : erreurs de syntaxe, résultat partiel")
        structures[path] = structure
        result.languages[path] = language
        result.graph.add_node(path, language=language, symbols=len(structure.symbols))

    index = FileIndex(structures)
    for path, structure in structures.items():
        language = result.languages[path]
        for imp in structure.imports:
            targets = resolve_import(language, imp, path, index)
            if not targets:
                if not imp.is_relative:
                    result.external.setdefault(path, {}).setdefault(imp.module, imp.line)
                continue
            for target in targets:
                if not result.graph.has_edge(path, target):
                    result.graph.add_edge(
                        path, target, line=imp.line, raw=imp.raw, module=imp.module
                    )
    return result
