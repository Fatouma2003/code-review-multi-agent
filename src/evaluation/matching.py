"""Appariement constats d'agents <-> commentaires de référence (stratégie configurable).

Critères examinés séparément pour chaque paire (constat, commentaire) :
1. fichier : même chemin normalisé (`file_ok`) ;
2. recouvrement de lignes : le constat recouvre une ligne modifiée du hunk ou la ligne précise du
   commentaire (`line_overlap_ok`) ;
3. localisation : conjonction des deux (`location_ok`) ;
4. catégorie : compatibilité taxonomique (`category_ok`, None si référence « other ») ;
5. similarité sémantique/lexicale : score du scorer fourni (`similarity`, `semantic_similarity`) ;
6. pertinence technique : catégorie du constat dans le périmètre des agents et texte non vide ;
7. agent compétent : l'agent émetteur est responsable de sa propre catégorie de constat. Aucune
   attribution d'un commentaire de référence à un agent n'est inventée.

Seuils (définis dans `MatchConfig`, donc avant l'évaluation finale) :
- catégories compatibles : `min_similarity` (0,15) ;
- catégorie de référence inconnue (« other ») : `unknown_category_similarity` (0,35) ;
- catégories incompatibles : `cross_category_similarity` (0,60), seulement si le contenu est très
  proche ; la catégorie reste signalée comme critère non satisfait ;
- `line_tolerance` (0 par défaut) ; `require_*` permettent de désactiver un critère explicitement.

Affectation par défaut : un pour un, gloutonne et déterministe par score décroissant. Les paires
candidates évincées sont marquées `ambiguous=True` (raison `already_assigned`). `allow_many_to_many`
permet explicitement plusieurs associations par constat/commentaire (stratégie documentée dans le
rapport), mais n'est pas le défaut.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from src.evaluation.schemas import MatchDecision, PredictedFinding, ReferenceComment
from src.evaluation.similarity import SimilarityScorer
from src.evaluation.taxonomy import (
    AGENT_CAPABILITIES,
    agent_is_competent,
    agent_responsibilities,
    categories_compatible,
)


@dataclass(frozen=True)
class MatchConfig:
    strategy: str = "one_to_one"  # "one_to_one" (défaut) ou "many_to_many"
    allow_many_to_many: bool = False
    min_similarity: float = 0.15  # catégories compatibles
    unknown_category_similarity: float = 0.35  # catégorie de référence « other »
    cross_category_similarity: float = 0.60  # catégories incompatibles : seulement si très proche
    line_tolerance: int = 0
    require_file_match: bool = True
    require_line_overlap: bool = True
    require_technical_relevance: bool = True
    require_competent_agent: bool = True
    active_statuses: frozenset[str] = field(default_factory=lambda: frozenset({"NEW", "MODIFIED"}))

    @property
    def effective_strategy(self) -> str:
        return "many_to_many" if self.allow_many_to_many else self.strategy

    def as_dict(self) -> dict:
        return {
            "strategy": self.effective_strategy,
            "allow_many_to_many": self.allow_many_to_many,
            "min_similarity": self.min_similarity,
            "unknown_category_similarity": self.unknown_category_similarity,
            "cross_category_similarity": self.cross_category_similarity,
            "line_tolerance": self.line_tolerance,
            "require_file_match": self.require_file_match,
            "require_line_overlap": self.require_line_overlap,
            "require_technical_relevance": self.require_technical_relevance,
            "require_competent_agent": self.require_competent_agent,
            "active_statuses": sorted(self.active_statuses),
            "assignment": (
                "plusieurs associations autorisées explicitement"
                if self.allow_many_to_many
                else "un pour un glouton déterministe par score décroissant"
            ),
        }


def _norm_path(path: str | None) -> str:
    return (path or "").replace("\\", "/").lstrip("./")


def file_ok(finding: PredictedFinding, ref: ReferenceComment) -> bool:
    """Critère fichier : même chemin normalisé non vide."""
    return bool(finding.path) and _norm_path(finding.path) == _norm_path(ref.path)


def line_overlap_ok(finding: PredictedFinding, ref: ReferenceComment, tolerance: int = 0) -> bool:
    """Critère recouvrement de lignes (indépendant du fichier)."""
    if finding.start_line is None:
        # Constat au niveau du fichier : localisable seulement si la référence l'est aussi.
        return ref.line is None and not ref.changed_new_lines and not ref.changed_old_lines
    start = finding.start_line - tolerance
    end = (finding.end_line or finding.start_line) + tolerance
    if ref.line is not None:
        return start <= ref.line <= end
    lines = ref.changed_new_lines or ref.changed_old_lines
    return any(start <= line <= end for line in lines)


def location_ok(finding: PredictedFinding, ref: ReferenceComment, tolerance: int = 0) -> bool:
    """Localisation = même fichier ET recouvrement de lignes."""
    return file_ok(finding, ref) and line_overlap_ok(finding, ref, tolerance)


def technical_relevance_ok(finding: PredictedFinding) -> bool:
    """Pertinence technique : catégorie dans le périmètre des agents et constat non vide."""
    return bool(finding.category in AGENT_CAPABILITIES and (finding.text or "").strip())


def competent_agent_ok(finding: PredictedFinding) -> bool | None:
    """L'agent émetteur est-il compétent pour la catégorie de son propre constat ?"""
    return agent_is_competent(finding.agent, finding.category)


def _reference_id(ref: ReferenceComment, index: int) -> str:
    return ref.comment_id or f"{ref.sample_id}#comment:{index}"


def _similarity_threshold(category_ok: bool | None, config: MatchConfig) -> float:
    if category_ok is True:
        return config.min_similarity
    if category_ok is None:
        return config.unknown_category_similarity
    return config.cross_category_similarity


def _justification(
    *,
    matched: bool,
    reason: str,
    file_match: bool,
    line_match: bool,
    category_ok: bool | None,
    similarity: float,
    threshold: float,
    technical_ok: bool,
    competent_ok: bool | None,
    satisfied: list[str],
    unsatisfied: list[str],
) -> str:
    if reason == "file_mismatch":
        return "Rejeté : fichiers différents (critère fichier non satisfait)."
    if reason == "location_mismatch":
        return "Rejeté : aucune ligne du constat ne recouvre les lignes modifiées/localisées."
    if reason == "not_technically_relevant":
        return "Rejeté : constat hors périmètre technique des agents ou texte vide."
    if reason == "agent_not_competent":
        return "Rejeté : l'agent émetteur n'est pas compétent pour la catégorie de son constat."
    if reason == "competent_agent_unverified":
        return (
            "Rejeté : agent émetteur inconnu, compétence non vérifiable "
            "(aucune attribution inventée)."
        )
    decision = "Apparié" if matched else "Rejeté"
    parts = [
        f"fichier={'OK' if file_match else 'KO'}",
        f"lignes={'OK' if line_match else 'KO'}",
        f"catégorie={category_ok}",
        f"similarité={similarity:.3f} (seuil {threshold:.3f})",
        f"pertinence={technical_ok}",
        f"agent_compétent={competent_ok}",
    ]
    if reason == "already_assigned":
        return (
            f"Ambigu : paire candidate (similarité {similarity:.3f}) évincée car un constat ou "
            "un commentaire était déjà associé dans l'affectation un pour un."
        )
    return (
        f"{decision} ({reason}) : " + ", ".join(parts)
        + f". Critères satisfaits: {', '.join(satisfied) or 'aucun'}; "
        + f"non satisfaits: {', '.join(unsatisfied) or 'aucun'}."
    )


@dataclass
class SampleMatch:
    decisions: list[MatchDecision]
    matches: list[MatchDecision]
    unmatched_findings: list[PredictedFinding]
    unmatched_references: list[ReferenceComment]
    ambiguous_count: int = 0


def _build_failed(
    finding: PredictedFinding,
    ref: ReferenceComment,
    r_index: int,
    *,
    file_match: bool,
    line_match: bool,
    category_ok: bool | None,
    config: MatchConfig,
    reason: str,
) -> MatchDecision:
    satisfied = []
    unsatisfied = []
    if file_match:
        satisfied.append("file")
    elif config.require_file_match:
        unsatisfied.append("file")
    if line_match:
        satisfied.append("line_overlap")
    elif config.require_line_overlap:
        unsatisfied.append("line_overlap")
    technical = technical_relevance_ok(finding)
    competent = competent_agent_ok(finding)
    if technical:
        satisfied.append("technical_relevance")
    elif config.require_technical_relevance:
        unsatisfied.append("technical_relevance")
    if competent is True:
        satisfied.append("competent_agent")
    elif competent is False and config.require_competent_agent:
        unsatisfied.append("competent_agent")
    evidence = {
        "file_ok": file_match,
        "line_overlap_ok": line_match,
        "location_ok": False,
        "category_ok": category_ok,
        "similarity": 0.0,
        "semantic_similarity": 0.0,
        "similarity_not_evaluated": "rejeté avant le calcul de similarité (localisation)",
        "technical_relevance_ok": technical,
        "competent_agent_ok": competent,
        "agent_allowed_categories": sorted(agent_responsibilities(finding.agent) or []),
    }
    return MatchDecision(
        sample_id=ref.sample_id,
        finding_id=finding.finding_id,
        reference_index=r_index,
        reference_id=_reference_id(ref, r_index),
        reference_message=ref.message,
        location_ok=False,
        file_ok=file_match,
        line_overlap_ok=line_match,
        category_ok=category_ok,
        similarity=0.0,
        semantic_similarity=0.0,
        score=0.0,
        technical_relevance_ok=technical,
        competent_agent_ok=competent,
        matched=False,
        final_decision="rejected",
        reason=reason,
        evidence=evidence,
        satisfied_criteria=satisfied,
        unsatisfied_criteria=unsatisfied,
        justification=_justification(
            matched=False,
            reason=reason,
            file_match=file_match,
            line_match=line_match,
            category_ok=category_ok,
            similarity=0.0,
            threshold=0.0,
            technical_ok=technical,
            competent_ok=competent,
            satisfied=satisfied,
            unsatisfied=unsatisfied,
        ),
    )


def match_sample(
    findings: list[PredictedFinding],
    references: list[ReferenceComment],
    scorer: SimilarityScorer,
    config: MatchConfig | None = None,
) -> SampleMatch:
    config = config or MatchConfig()
    active = [f for f in findings if f.status in config.active_statuses]
    decisions: list[MatchDecision] = []

    for finding in active:
        allowed = agent_responsibilities(finding.agent)
        for r_index, ref in enumerate(references):
            sample_id = ref.sample_id
            file_match = file_ok(finding, ref)
            line_match = line_overlap_ok(finding, ref, config.line_tolerance)
            location_match = (
                (file_match or not config.require_file_match)
                and (line_match or not config.require_line_overlap)
            )
            category_ok = categories_compatible(ref.category, finding.category)
            if not file_match and config.require_file_match:
                decisions.append(
                    _build_failed(
                        finding, ref, r_index, file_match=False, line_match=line_match,
                        category_ok=category_ok, config=config, reason="file_mismatch",
                    )
                )  # fmt: skip
                continue
            if not line_match and config.require_line_overlap:
                decisions.append(
                    _build_failed(
                        finding, ref, r_index, file_match=file_match, line_match=False,
                        category_ok=category_ok, config=config, reason="location_mismatch",
                    )
                )  # fmt: skip
                continue

            similarity = float(scorer.score(finding.text, ref.message))
            threshold = _similarity_threshold(category_ok, config)
            technical = technical_relevance_ok(finding)
            competent = competent_agent_ok(finding)
            semantic_ok = similarity >= threshold
            satisfied: list[str] = []
            unsatisfied: list[str] = []
            if location_match:
                satisfied.append("file" if file_match else "file_non_requis")
                satisfied.append("line_overlap" if line_match else "ligne_non_requise")
            if category_ok is True:
                satisfied.append("category")
            elif category_ok is False:
                unsatisfied.append("category")
            # None : référence « other », catégorie non déterminable (ni satisfaite ni inventée)
            if technical:
                satisfied.append("technical_relevance")
            elif config.require_technical_relevance:
                unsatisfied.append("technical_relevance")
            if competent is True:
                satisfied.append("competent_agent")
            elif competent is False and config.require_competent_agent:
                unsatisfied.append("competent_agent")
            if semantic_ok:
                satisfied.append("semantic_similarity")
            else:
                unsatisfied.append("semantic_similarity")

            passes_technical = technical or not config.require_technical_relevance
            passes_competent = (
                not config.require_competent_agent
                or competent is True
            )
            if not passes_technical:
                reason, matched = "not_technically_relevant", False
            elif config.require_competent_agent and competent is None:
                reason, matched = "competent_agent_unverified", False
            elif not passes_competent:
                reason, matched = "agent_not_competent", False
            elif category_ok is False:
                matched = semantic_ok
                reason = "matched" if matched else "category_mismatch"
            elif category_ok is None:
                matched = semantic_ok
                reason = "matched" if matched else "similarity_too_low_for_unknown_category"
            else:
                matched = semantic_ok
                reason = "matched" if matched else "similarity_too_low"

            score = similarity + (0.1 if category_ok else 0.0)
            evidence = {
                "file_ok": file_match,
                "line_overlap_ok": line_match,
                "location_ok": location_match,
                "category_ok": category_ok,
                "similarity": round(similarity, 4),
                "semantic_similarity": round(similarity, 4),
                "similarity_threshold_applied": threshold,
                "similarity_metric": "score du scorer fourni (TF-IDF lexical par défaut)",
                "technical_relevance_ok": technical,
                "competent_agent_ok": competent,
                "agent_allowed_categories": sorted(allowed or []),
                "category_note": (
                    "catégorie de référence inconnue : seuil renforcé, aucune attribution d'agent"
                    if category_ok is None
                    else None
                ),
            }
            decisions.append(
                MatchDecision(
                    sample_id=sample_id,
                    finding_id=finding.finding_id,
                    reference_index=r_index,
                    reference_id=_reference_id(ref, r_index),
                    reference_message=ref.message,
                    location_ok=location_match,
                    file_ok=file_match,
                    line_overlap_ok=line_match,
                    category_ok=category_ok,
                    similarity=round(similarity, 4),
                    semantic_similarity=round(similarity, 4),
                    score=round(score, 4),
                    technical_relevance_ok=technical,
                    competent_agent_ok=competent,
                    matched=matched,
                    final_decision="matched" if matched else "rejected",
                    reason=reason,
                    evidence=evidence,
                    satisfied_criteria=satisfied,
                    unsatisfied_criteria=unsatisfied,
                    justification=_justification(
                        matched=matched,
                        reason=reason,
                        file_match=file_match,
                        line_match=line_match,
                        category_ok=category_ok,
                        similarity=similarity,
                        threshold=threshold,
                        technical_ok=technical,
                        competent_ok=competent,
                        satisfied=satisfied,
                        unsatisfied=unsatisfied,
                    ),
                )
            )

    candidates = sorted(
        (d for d in decisions if d.matched),
        key=lambda d: (-d.score, d.finding_id, d.reference_index),
    )
    if config.allow_many_to_many:
        matches = list(candidates)
        used_findings = {d.finding_id for d in matches}
        used_refs = {d.reference_index for d in matches}
    else:
        used_findings: set[str] = set()
        used_refs: set[int] = set()
        matches = []
        for decision in candidates:
            if decision.finding_id in used_findings or decision.reference_index in used_refs:
                decision.matched = False
                decision.reason = "already_assigned"
                decision.final_decision = "ambiguous"
                decision.ambiguous = True
                decision.unsatisfied_criteria = [
                    *decision.unsatisfied_criteria,
                    "unique_assignment",
                ]
                decision.justification = _justification(
                    matched=False,
                    reason="already_assigned",
                    file_match=decision.file_ok,
                    line_match=decision.line_overlap_ok,
                    category_ok=decision.category_ok,
                    similarity=decision.similarity,
                    threshold=0.0,
                    technical_ok=bool(decision.technical_relevance_ok),
                    competent_ok=decision.competent_agent_ok,
                    satisfied=decision.satisfied_criteria,
                    unsatisfied=decision.unsatisfied_criteria,
                )
                continue
            used_findings.add(decision.finding_id)
            used_refs.add(decision.reference_index)
            matches.append(decision)

    ambiguous_count = sum(1 for d in decisions if d.ambiguous)
    return SampleMatch(
        decisions=decisions,
        matches=matches,
        unmatched_findings=[f for f in active if f.finding_id not in used_findings],
        unmatched_references=[r for i, r in enumerate(references) if i not in used_refs],
        ambiguous_count=ambiguous_count,
    )
