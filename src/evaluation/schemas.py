"""Schémas normalisés partagés par les évaluations (CodeReviewer, SWE-bench)."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ReferenceComment(BaseModel):
    """Commentaire de revue de référence, normalisé.

    `changed_new_lines` / `changed_old_lines` sont les lignes modifiées du hunk. Quand le dataset
    ne donne pas de ligne précise (CodeReviewer), la localisation est « au niveau du hunk ».
    """

    sample_id: str
    project: str | None = None
    language: str | None = None
    path: str
    message: str
    category: str = "other"
    category_confidence: float = 0.0
    line: int | None = None  # ligne précise si le dataset la fournit
    changed_new_lines: list[int] = Field(default_factory=list)
    changed_old_lines: list[int] = Field(default_factory=list)
    comment_id: str | None = None


class PredictedFinding(BaseModel):
    """Constat produit par un agent, projeté dans l'espace d'évaluation."""

    sample_id: str
    finding_id: str
    agent: str
    raw_category: str
    category: str  # catégorie de la taxonomie commune
    path: str | None = None
    start_line: int | None = None
    end_line: int | None = None
    severity: str = "LOW"
    status: str = "NEW"
    text: str = ""


class MatchDecision(BaseModel):
    sample_id: str
    finding_id: str
    reference_index: int
    location_ok: bool
    category_ok: bool | None  # None : catégorie de référence inconnue
    similarity: float
    score: float
    matched: bool
    reason: str
    reference_id: str | None = None
    reference_message: str = ""
    file_ok: bool = False
    line_overlap_ok: bool = False
    technical_relevance_ok: bool | None = None
    competent_agent_ok: bool | None = None
    semantic_similarity: float = 0.0
    evidence: dict = Field(default_factory=dict)
    satisfied_criteria: list[str] = Field(default_factory=list)
    unsatisfied_criteria: list[str] = Field(default_factory=list)
    final_decision: str = "rejected"
    justification: str = ""
    ambiguous: bool = False


class AgentOutcome(BaseModel):
    """Résultat des agents sur un échantillon. Une erreur n'est jamais comptée comme « 0 constat »."""  # noqa: E501

    sample_id: str
    findings: list[PredictedFinding] = Field(default_factory=list)
    agent_errors: dict[str, str] = Field(default_factory=dict)
    skipped_reason: str | None = None

    @property
    def usable(self) -> bool:
        return self.skipped_reason is None
