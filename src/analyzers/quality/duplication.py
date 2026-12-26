"""Détection conservatrice de blocs de lignes dupliqués, indépendante du langage."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Collection

from src.core.matching import text_digest

COMMENT_PREFIXES = ("#", "//", "/*", "*", "<!--", "--")


def _normalize_lines(source: str) -> list[tuple[int, str]]:
    result = []
    for number, raw in enumerate(source.splitlines(), start=1):
        value = re.sub(r"\s+", " ", raw).strip()
        if not value or value.startswith(COMMENT_PREFIXES):
            continue
        result.append((number, value))
    return result


def find_duplicate_blocks(
    files: dict[str, str],
    min_lines: int = 6,
    max_findings: int = 100,
    target_files: Collection[str] | None = None,
):
    """
    Trouve les séquences identiques entre fichiers distincts.

    Tous les fichiers participent à la comparaison. Lorsque target_files
    est fourni, seuls les fichiers ciblés peuvent produire des constats.

    None conserve le comportement historique.
    Un ensemble vide ne produit aucun constat.
    """
    if target_files is None:
        targets = set(files)
    else:
        targets = set(target_files) & set(files)

    if not targets or max_findings <= 0:
        return []

    occurrences = defaultdict(list)

    for path, source in sorted(files.items()):
        lines = _normalize_lines(source)
        if len(lines) < min_lines:
            continue

        seen_in_file = set()

        for index in range(len(lines) - min_lines + 1):
            block = tuple(
                text for _, text in lines[index : index + min_lines]
            )

            if block in seen_in_file:
                continue

            seen_in_file.add(block)
            occurrences[block].append(
                (
                    path,
                    lines[index][0],
                    lines[index + min_lines - 1][0],
                )
            )

    findings = []
    spans: dict[str, list[tuple[int, int, frozenset[str]]]] = defaultdict(list)

    for block, places in occurrences.items():
        selected = {}

        for path, start, end in places:
            selected.setdefault(path, (start, end))

        paths = sorted(selected)

        if len(paths) < 2:
            continue

        path_set = frozenset(paths)
        target_paths = [path for path in paths if path in targets]

        for path in target_paths:
            others = [other for other in paths if other != path]
            start, end = selected[path]

            if any(
                old_others == path_set
                and not (end < old_start or start > old_end)
                for old_start, old_end, old_others in spans[path]
            ):
                continue

            spans[path].append((start, end, path_set))

            findings.append(
                {
                    "file": path,
                    "line": start,
                    "end_line": end,
                    "other_files": others,
                    # Condensé du contenu du bloc : identifie le bloc indépendamment de sa position.
                    "block_hash": text_digest("\n".join(block)),
                    "evidence": (
                        f"Bloc de {min_lines} lignes identique à : "
                        f"{', '.join(others[:5])}"
                    ),
                }
            )

            if len(findings) >= max_findings:
                return findings

    return findings
