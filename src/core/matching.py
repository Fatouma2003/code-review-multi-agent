"""Appariement BASE/HEAD des constats, indépendant des numéros de ligne.

Problème résolu : comparer des constats avec une clé qui contient un numéro de ligne, un titre
trop générique ou aucun identifiant d'occurrence produit de faux « NEW/FIXED » (décalage de lignes)
et masque de vraies régressions (deux occurrences d'une même règle dans un fichier).

Principe :
1. appariement **un pour un** (multi-ensemble) sur l'empreinte exacte ;
2. pour les constats restants, appariement par **groupe** (partie avant « @@ » de l'empreinte), dans
   l'ordre des lignes : le constat est alors « modifié » (même règle/élément, contenu différent) ;
3. ce qui reste côté HEAD est NEW, ce qui reste côté BASE est FIXED.
"""

from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from dataclasses import dataclass

from src.core.schemas import Finding

SEPARATOR = "@@"


def make_fingerprint(group: str, detail: str = "") -> str:
    """Construit une empreinte « groupe@@détail » (détail vide = empreinte de groupe seul)."""
    return f"{group}{SEPARATOR}{detail}"


def fingerprint_group(fingerprint: str | None) -> str | None:
    """Retourne le groupe d'une empreinte, ou None si elle n'en possède pas."""
    if not fingerprint or SEPARATOR not in fingerprint:
        return None
    return fingerprint.rpartition(SEPARATOR)[0]


def text_digest(text: str) -> str:
    """Condensé court d'un texte normalisé (espaces repliés)."""
    normalized = re.sub(r"\s+", " ", text).strip()
    return hashlib.sha1(normalized.encode("utf-8")).hexdigest()[:12]


@dataclass(frozen=True)
class Pair:
    """Résultat d'appariement : base et/ou head, et indicateur d'appariement exact."""

    base: Finding | None
    head: Finding | None
    exact: bool = False


def _sort_key(finding: Finding) -> tuple[int, str]:
    return (finding.line or 0, finding.id)


def effective_fingerprint(finding: Finding) -> str:
    """Empreinte du constat, ou à défaut une empreinte dérivée de ses champs (outil, catégorie,
    fichier, titre) et de son contenu : même comportement que l'ancienne clé de comparaison, mais
    avec appariement un pour un, donc sans écraser les occurrences multiples."""
    if finding.fingerprint:
        return finding.fingerprint
    group = f"legacy|{finding.tool}|{finding.category}|{finding.file or ''}|{finding.title}"
    return make_fingerprint(group, text_digest(finding.evidence or ""))


def pair_findings(base: list[Finding], head: list[Finding]) -> list[Pair]:
    """Apparie les constats BASE et HEAD. Chaque constat n'apparaît que dans une seule paire."""
    base_by_fp: dict[str, list[Finding]] = defaultdict(list)
    for finding in sorted(base, key=_sort_key):
        base_by_fp[effective_fingerprint(finding)].append(finding)

    pairs: list[Pair] = []
    unmatched_head: list[Finding] = []

    for finding in sorted(head, key=_sort_key):
        candidates = base_by_fp.get(effective_fingerprint(finding))
        if candidates:
            pairs.append(Pair(candidates.pop(0), finding, exact=True))
        else:
            unmatched_head.append(finding)

    unmatched_base = [item for items in base_by_fp.values() for item in items]

    base_by_group: dict[str, list[Finding]] = defaultdict(list)
    for finding in sorted(unmatched_base, key=_sort_key):
        group = fingerprint_group(effective_fingerprint(finding))
        if group is not None:
            base_by_group[group].append(finding)

    consumed: set[int] = set()
    leftover_head: list[Finding] = []
    for finding in unmatched_head:
        group = fingerprint_group(effective_fingerprint(finding))
        candidates = base_by_group.get(group) if group is not None else None
        if candidates:
            partner = candidates.pop(0)
            consumed.add(id(partner))
            pairs.append(Pair(partner, finding, exact=False))
        else:
            leftover_head.append(finding)

    pairs.extend(Pair(None, finding) for finding in leftover_head)
    pairs.extend(Pair(finding, None) for finding in unmatched_base if id(finding) not in consumed)
    return pairs
