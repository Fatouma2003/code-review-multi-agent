"""Alignement des chemins BASE/HEAD pour les fichiers renommés.

Sans alignement, un fichier renommé apparaît comme supprimé (ancien chemin) puis ajouté (nouveau
chemin) : tous ses constats préexistants de dette et de sécurité deviennent « FIXED » + « NEW ».
On renomme donc, côté BASE, l'ancien chemin vers le nouveau avant de comparer.

Ne s'applique PAS à l'agent des dépendances : un fichier renommé que d'autres fichiers importent
encore sous son ancien nom est une vraie rupture de dépendance, qu'il doit voir.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any


def build_rename_map(changes: Iterable[Mapping[str, Any]]) -> dict[str, str]:
    """Retourne {ancien_chemin: nouveau_chemin} pour les renommages (statut « renamed »)."""
    renames: dict[str, str] = {}
    for item in changes:
        old, new = item.get("previous_filename"), item.get("filename")
        status = str(item.get("status", "")).lower()
        if old and new and old != new and status in {"renamed", "rename", "r", ""}:
            renames[str(old)] = str(new)
    return renames


def align_base_files(base_files: Mapping[str, str], renames: Mapping[str, str]) -> dict[str, str]:
    """Copie de `base_files` où les chemins renommés portent leur nouveau nom."""
    aligned: dict[str, str] = {}
    for path, content in base_files.items():
        target = renames.get(path, path)
        # Sécurité : ne jamais écraser un fichier déjà présent sous ce nom.
        aligned[target if target not in aligned else path] = content
    return aligned


def align_changed_paths(changed: Iterable[str], renames: Mapping[str, str]) -> set[str]:
    """Ensemble des chemins modifiés exprimés avec les nouveaux noms."""
    return {renames.get(path, path) for path in changed}
