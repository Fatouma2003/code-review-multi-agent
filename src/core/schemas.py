"""Contrat commun des résultats de tous les agents (modèle normalisé Pydantic)."""

from __future__ import annotations

import hashlib
from enum import StrEnum

from pydantic import BaseModel, Field


class Severity(StrEnum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class RegressionStatus(StrEnum):
    """Position d'un résultat entre l'état BASE et l'état HEAD."""

    NEW = "NEW"  # absent de BASE, présent dans HEAD : introduit par la PR
    EXISTING = "EXISTING"  # présent des deux côtés
    FIXED = "FIXED"  # présent dans BASE, absent de HEAD
    MODIFIED = "MODIFIED"  # présent des deux côtés mais aggravé ou changé
    UNKNOWN = "UNKNOWN"  # comparaison impossible


class Confidence(StrEnum):
    CONFIRMED = "CONFIRMED"  # confirmé par un outil
    POTENTIAL = "POTENTIAL"  # problème potentiel
    TO_VERIFY = "TO_VERIFY"  # alerte à vérifier
    INCONCLUSIVE = "INCONCLUSIVE"  # résultat non concluant


class Finding(BaseModel):
    """Résultat normalisé : un problème (ou un constat) produit par un agent."""

    id: str
    agent: str
    language: str | None = None
    file: str | None = None
    line: int | None = Field(default=None, ge=1)
    end_line: int | None = Field(default=None, ge=1)
    category: str
    severity: Severity
    title: str
    description: str  # constat technique, produit par l'outil (jamais par le LLM)
    evidence: str = ""  # preuve exploitable : relation, extrait, métrique
    tool: str  # outil source
    status: RegressionStatus = RegressionStatus.UNKNOWN
    base_state: str | None = None
    head_state: str | None = None
    recommendation: str = ""
    confidence: Confidence | None = None
    explanation: str | None = None  # explication rédigée par le LLM (distincte du constat)
    # Empreinte stable, indépendante des numéros de ligne, utilisée pour apparier un constat de
    # BASE avec son équivalent de HEAD (voir src/core/matching.py). Format : « groupe@@détail ».
    fingerprint: str | None = None

    @property
    def introduced_by_pr(self) -> bool:
        return self.status == RegressionStatus.NEW


def make_finding_id(prefix: str, *parts: str) -> str:
    """Identifiant stable et reproductible : même constat -> même identifiant."""
    digest = hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()[:10]
    return f"{prefix}-{digest}"
