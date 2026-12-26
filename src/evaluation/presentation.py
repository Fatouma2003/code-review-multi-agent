"""Blocs de lecture destinés aux utilisateurs non experts des benchmarks.

Format normalisé (jamais de valeurs inventées) :
Résultat / Signification / Population évaluée / Cas exclus / Interprétation / Limite / Exemples.
"""

from __future__ import annotations


def plain_language(
    *,
    result: str,
    meaning: str,
    population_evaluated: int | str,
    cases_excluded: int | str,
    interpretation: str,
    limitation: str,
    examples: str,
) -> dict:
    return {
        "result": result,
        "meaning": meaning,
        "population_evaluated": population_evaluated,
        "cases_excluded": cases_excluded,
        "interpretation": interpretation,
        "limitation": limitation,
        "examples": examples,
    }
