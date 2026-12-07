
"""Détection des langages de programmation à partir de chemins de fichiers."""

from __future__ import annotations

import logging
import os
from collections.abc import Iterable
from fnmatch import fnmatchcase
from pathlib import Path, PurePosixPath

import yaml
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parents[2] / "config" / "languages.yaml"


class LanguageInfo(BaseModel):
    """Description d'un langage pris en charge (issue de languages.yaml)."""

    name: str
    display_name: str
    extensions: list[str]
    config_files: list[str] = Field(default_factory=list)


class DetectionResult(BaseModel):
    """Résultat d'une détection de langages."""

    # langage -> fichiers sources
    files_by_language: dict[str, list[str]] = Field(default_factory=dict)

    # nom du langage non supporté -> fichiers
    unsupported_files: dict[str, list[str]] = Field(default_factory=dict)

    # langage -> fichiers de configuration de projet trouvés
    project_config_files: dict[str, list[str]] = Field(default_factory=dict)

    # fichiers sans rapport avec l'analyse (docs, images, dossiers exclus...)
    ignored_files: list[str] = Field(default_factory=list)

    @property
    def languages(self) -> list[str]:
        """Langages détectés, du plus présent au moins présent."""
        return sorted(
            self.files_by_language,
            key=lambda lang: (-len(self.files_by_language[lang]), lang),
        )

    def summary(self) -> dict[str, int]:
        """Nombre de fichiers par langage détecté."""
        return {
            lang: len(files)
            for lang, files in self.files_by_language.items()
        }


class LanguageDetector:
    """Détecte les langages d'un ensemble de fichiers selon languages.yaml."""

    def __init__(self, config_path: Path | None = None) -> None:
        raw = self._load_yaml(config_path or DEFAULT_CONFIG_PATH)

        self._languages: dict[str, LanguageInfo] = {
            name: LanguageInfo(name=name, **data)
            for name, data in raw.get("languages", {}).items()
        }

        self._ext_to_lang: dict[str, str] = {}
        self._config_patterns: list[tuple[str, str]] = []

        for info in self._languages.values():
            for ext in info.extensions:
                self._ext_to_lang[ext.lower()] = info.name

            for cfg in info.config_files:
                self._config_patterns.append((cfg, info.name))

        self._unsupported_ext: dict[str, str] = {
            ext.lower(): lang
            for ext, lang in raw.get("known_unsupported", {}).items()
        }

        self._ignored_dirs: set[str] = set(
            raw.get("ignored_directories", [])
        )

    @staticmethod
    def _load_yaml(path: Path) -> dict:
        if not path.is_file():
            raise FileNotFoundError(
                f"Fichier de configuration des langages introuvable : {path}"
            )

        with path.open(encoding="utf-8") as handle:
            return yaml.safe_load(handle) or {}

    @property
    def supported_languages(self) -> list[str]:
        return sorted(self._languages)

    @staticmethod
    def _normalize(path: str) -> str:
        """Unifie les séparateurs (Windows/Linux) et retire un éventuel './' initial."""
        return path.replace("\\", "/").removeprefix("./")

    def _is_in_ignored_dir(self, path: PurePosixPath) -> bool:
        return any(
            part in self._ignored_dirs
            for part in path.parts[:-1]
        )

    def detect_language(self, path: str) -> str | None:
        """Retourne le langage supporté d'un fichier, ou None."""
        suffix = PurePosixPath(self._normalize(path)).suffix.lower()
        return self._ext_to_lang.get(suffix)

    def detect(self, file_paths: Iterable[str]) -> DetectionResult:
        """Classe une liste de chemins (ex. fichiers modifiés d'une Pull Request)."""
        result = DetectionResult()

        for raw_path in file_paths:
            path = self._normalize(raw_path)
            pure = PurePosixPath(path)

            if self._is_in_ignored_dir(pure):
                result.ignored_files.append(path)
                continue

            config_language = next(
                (
                    language
                    for pattern, language in self._config_patterns
                    if fnmatchcase(pure.name, pattern)
                ),
                None,
            )

            if config_language is not None:
                result.project_config_files.setdefault(
                    config_language, []
                ).append(path)
                continue

            suffix = pure.suffix.lower()

            if suffix in self._ext_to_lang:
                language = self._ext_to_lang[suffix]
                result.files_by_language.setdefault(language, []).append(path)

            elif suffix in self._unsupported_ext:
                language = self._unsupported_ext[suffix]
                result.unsupported_files.setdefault(language, []).append(path)

            else:
                result.ignored_files.append(path)

        if result.unsupported_files:
            logger.warning(
                "Langages non pris en charge détectés : %s",
                sorted(result.unsupported_files),
            )

        return result

    def detect_directory(
        self,
        root: Path,
        max_files: int = 50_000,
    ) -> DetectionResult:
        """Parcourt un dossier local (sans suivre les liens symboliques) et détecte les langages."""
        root = Path(root)

        if not root.is_dir():
            raise NotADirectoryError(f"Dossier introuvable : {root}")

        if max_files < 1:
            raise ValueError("max_files doit être supérieur ou égal à 1")

        paths: list[str] = []
        limit_reached = False

        for current, dirs, files in os.walk(root, followlinks=False):
            dirs[:] = sorted(
                directory
                for directory in dirs
                if directory not in self._ignored_dirs
            )

            for name in sorted(files):
                paths.append(
                    Path(current, name).relative_to(root).as_posix()
                )

                if len(paths) >= max_files:
                    limit_reached = True
                    break

            if limit_reached:
                break

        if limit_reached:
            logger.warning(
                "Limite de %d fichiers atteinte, parcours interrompu.",
                max_files,
            )

        return self.detect(paths)
