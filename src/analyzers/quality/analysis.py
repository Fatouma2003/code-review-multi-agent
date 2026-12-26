
"""Analyse déterministe des dettes techniques pour les langages Tree-sitter du projet."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Collection, Mapping
from pathlib import PurePosixPath

from src.analyzers.quality.duplication import find_duplicate_blocks
from src.analyzers.quality.metrics import extract_declarations
from src.analyzers.quality.models import QualityThresholds
from src.core.matching import make_fingerprint
from src.core.schemas import Confidence, Finding, RegressionStatus, Severity, make_finding_id
from src.language_engine.parser import TreeSitterParser

_ANONYMOUS = re.compile(r"<anonymous@\d+>")


def _stable_name(name: str) -> str:
    """Nom sans numéro de ligne, pour que l'empreinte survive à un décalage de lignes."""
    return _ANONYMOUS.sub("<anonymous>", name)


class QualityAnalyzer:
    """Analyse les métriques syntaxiques et duplications sans modifier le code."""

    def __init__(
        self, parser: TreeSitterParser | None = None, thresholds: QualityThresholds | None = None
    ):
        self.parser = parser or TreeSitterParser()
        self.thresholds = thresholds or QualityThresholds()

    @staticmethod
    def _grammar(language: str, path: str) -> str:
        if language == "typescript" and PurePosixPath(path).suffix.lower() == ".tsx":
            return "tsx"
        return language

    def analyze(
        self,
        files: Mapping[str, str],
        languages_by_path: Mapping[str, str | None],
        target_files: Collection[str] | None = None,
    ):
        findings: list[Finding] = []
        parse_errors: list[str] = []
        supported_sources: dict[str, str] = {}
        # Rang d'une déclaration parmi celles de même nom dans un fichier (ex. plusieurs « _ »).
        ordinals: dict[tuple[str, str, str], int] = defaultdict(int)

        def stable_keys(category: str, path: str, name: str) -> dict:
            stable = _stable_name(name)
            ordinals[(category, path, stable)] += 1
            return {
                "fingerprint": make_fingerprint(f"TD|{category}|{path}|{stable}"),
                "id_key": (stable, str(ordinals[(category, path, stable)])),
            }

        # None conserve l'analyse complète historique.
        # Un ensemble vide signifie qu'aucun fichier ne doit être analysé.
        if target_files is None:
            targets = set(files)
        else:
            targets = set(target_files) & set(files)

        if not targets:
            return findings, parse_errors

        # Tous les fichiers ayant un langage reconnu peuvent servir
        # de références pour la détection des duplications.
        # Ils ne produiront pas nécessairement de constats.
        for path, source in files.items():
            if languages_by_path.get(path):
                supported_sources[path] = source

        # Les métriques syntaxiques et les erreurs de parsing
        # concernent uniquement les fichiers ciblés.
        for path in sorted(targets):
            source = files[path]
            language = languages_by_path.get(path)

            if not language:
                continue

            grammar = self._grammar(language, path)

            try:
                tree = self.parser.parse(source, grammar)
            except Exception as exc:
                parse_errors.append(
                    f"{path} (analyse indisponible : {type(exc).__name__})"
                )
                continue

            if tree.root_node.has_error:
                parse_errors.append(path)

            functions, classes = extract_declarations(tree.root_node, grammar)

            for name, start, end, complexity in functions:
                length = end - start + 1

                if complexity > self.thresholds.max_cyclomatic_complexity:
                    severity = (
                        Severity.HIGH
                        if complexity > self.thresholds.max_cyclomatic_complexity * 2
                        else Severity.MEDIUM
                    )

                    findings.append(
                        self._finding(
                            "complexity",
                            language,
                            path,
                            start,
                            end,
                            f"Complexité excessive : {name}",
                            (
                                f"La fonction {name} présente une complexité"
                                f" cyclomatique estimée à "
                                f"{complexity}."
                            ),
                            (
                                f"complexity={complexity}; "
                                f"threshold={self.thresholds.max_cyclomatic_complexity}"
                            ),
                            severity,
                            (
                                "Extraire des décisions dans des fonctions plus petites et"
                                " simplifier les conditions."
                            ),
                            f"complexity={complexity}",
                            **stable_keys("complexity", path, name),
                        )
                    )

                if length > self.thresholds.max_function_lines:
                    severity = (
                        Severity.HIGH
                        if length > self.thresholds.max_function_lines * 2
                        else Severity.MEDIUM
                    )

                    findings.append(
                        self._finding(
                            "long_function",
                            language,
                            path,
                            start,
                            end,
                            f"Fonction trop longue : {name}",
                            f"La fonction {name} occupe {length} lignes.",
                            f"lines={length}; threshold={self.thresholds.max_function_lines}",
                            severity,
                            (
                                "Découper la fonction en unités cohérentes ayant une"
                                " responsabilité unique."
                            ),
                            f"lines={length}",
                            **stable_keys("long_function", path, name),
                        )
                    )

            for name, start, end in classes:
                length = end - start + 1

                if length > self.thresholds.max_class_lines:
                    findings.append(
                        self._finding(
                            "large_class",
                            language,
                            path,
                            start,
                            end,
                            f"Type trop volumineux : {name}",
                            f"Le type {name} occupe {length} lignes.",
                            f"lines={length}; threshold={self.thresholds.max_class_lines}",
                            Severity.MEDIUM,
                            "Répartir les responsabilités entre plusieurs types cohérents.",
                            f"lines={length}",
                            **stable_keys("large_class", path, name),
                        )
                    )

        # Les fichiers inchangés servent de références pour les duplications.
        # Seuls les fichiers ciblés peuvent produire des constats.
        for item in find_duplicate_blocks(
            supported_sources,
            self.thresholds.min_duplicate_lines,
            self.thresholds.max_duplicate_findings,
            target_files=targets,
        ):
            path = str(item["file"])
            others = item["other_files"]

            findings.append(
                self._finding(
                    "code_duplication",
                    languages_by_path.get(path),
                    path,
                    int(item["line"]),
                    int(item["end_line"]),
                    f"Bloc de code dupliqué (ligne {int(item['line'])})",
                    "Un bloc de code identique est présent dans plusieurs fichiers.",
                    str(item["evidence"]),
                    Severity.MEDIUM,
                    "Extraire le comportement commun dans une fonction ou un module partagé.",
                    f"duplicate_with={','.join(others)}",
                    tool="duplicate-block-detector",
                    fingerprint=make_fingerprint(
                        f"TD|code_duplication|{path}|{','.join(sorted(others))}",
                        str(item["block_hash"]),
                    ),
                    id_key=(str(item["block_hash"]),),
                )
            )

        return findings, parse_errors

    @staticmethod
    def _finding(
        category,
        language,
        path,
        line,
        end_line,
        title,
        description,
        evidence,
        severity,
        recommendation,
        head_state,
        tool="tree-sitter-quality",
        fingerprint=None,
        id_key=None,
    ):
        return Finding(
            id=make_finding_id("TD", category, path, *(id_key or (title,))),
            fingerprint=fingerprint,
            agent="technical_debt_agent",
            language=language,
            file=path,
            line=line,
            end_line=end_line,
            category=category,
            severity=severity,
            title=title,
            description=description,
            evidence=evidence,
            tool=tool,
            status=RegressionStatus.UNKNOWN,
            head_state=head_state,
            recommendation=recommendation,
            confidence=Confidence.CONFIRMED,
        )
