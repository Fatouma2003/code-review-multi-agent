"""Analyse de diffs unifiés, partagée par les évaluations CodeReviewer et SWE-bench."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

HUNK_HEADER = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
_FILE_HEADER = re.compile(r"^diff --git a/(.+?) b/(.+)$")


@dataclass
class Hunk:
    old_start: int
    new_start: int
    old_len: int | None = None
    new_len: int | None = None
    lines: list[tuple[str, str]] = field(default_factory=list)  # (' ' | '+' | '-', texte)

    def old_range(self) -> tuple[int, int]:
        length = self.old_len if self.old_len is not None else sum(t in " -" for t, _ in self.lines)
        return self.old_start, self.old_start + max(length, 1) - 1

    def new_range(self) -> tuple[int, int]:
        length = self.new_len if self.new_len is not None else sum(t in " +" for t, _ in self.lines)
        return self.new_start, self.new_start + max(length, 1) - 1


def parse_hunks(patch: str) -> list[Hunk]:
    """Découpe un diff en hunks. Sans en-tête `@@`, le texte entier est un seul hunk."""
    hunks: list[Hunk] = []
    current: Hunk | None = None
    for raw in patch.splitlines():
        header = HUNK_HEADER.match(raw)
        if header:
            current = Hunk(
                old_start=int(header.group(1)),
                new_start=int(header.group(3)),
                old_len=int(header.group(2)) if header.group(2) is not None else 1,
                new_len=int(header.group(4)) if header.group(4) is not None else 1,
            )
            hunks.append(current)
            continue
        if raw.startswith(("diff --git", "index ", "--- ", "+++ ")) and current is None:
            continue
        if current is None:
            current = Hunk(old_start=1, new_start=1)
            hunks.append(current)
        if raw.startswith("\\"):  # « \ No newline at end of file »
            continue
        tag = raw[:1] if raw[:1] in {"+", "-", " "} else " "
        text = raw[1:] if raw[:1] in {"+", "-", " "} else raw
        current.lines.append((tag, text))
    return hunks


def split_file_diffs(patch: str) -> dict[str, str]:
    """Découpe un diff multi-fichiers : {chemin (côté b) : texte du diff de ce fichier}."""
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for line in patch.splitlines():
        match = _FILE_HEADER.match(line)
        if match:
            current = match.group(2)
            sections[current] = [line]
        elif current is not None:
            sections[current].append(line)
    return {path: "\n".join(lines) for path, lines in sections.items()}


@dataclass
class FileChange:
    path: str
    hunks: list[Hunk]

    def old_ranges(self) -> list[tuple[int, int]]:
        return [h.old_range() for h in self.hunks]

    def new_ranges(self) -> list[tuple[int, int]]:
        return [h.new_range() for h in self.hunks]


def parse_patch(patch: str) -> list[FileChange]:
    """Fichiers modifiés par un patch git, avec leurs hunks."""
    return [
        FileChange(path=path, hunks=parse_hunks(section))
        for path, section in split_file_diffs(patch).items()
    ]
