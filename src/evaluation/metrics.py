"""Métriques d'évaluation, avec intervalles de confiance et lignes de base.

Choix méthodologiques (voir docs/EVALUATION_CODEREVIEWER.md) :
- les métriques sont rapportées **par tâche** et ne sont jamais fusionnées en un score unique ;
- une métrique indéfinie (dénominateur nul) vaut `None`, pas 0 ;
- la précision est une **borne inférieure** : un constat non apparié peut être un vrai problème que
  le relecteur humain n'a pas commenté ;
- le rappel est donné sur tous les commentaires ET sur le sous-ensemble « adressable » (catégories
  que des agents d'analyse statique peuvent émettre).
"""

from __future__ import annotations

import math
import random
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from src.evaluation.schemas import PredictedFinding, ReferenceComment
from src.evaluation.taxonomy import AGENT_CAPABILITIES


def _ratio(num: float, den: float) -> float | None:
    return num / den if den else None


def prf(tp: int, fp: int, fn: int) -> dict[str, float | None]:
    precision, recall = _ratio(tp, tp + fp), _ratio(tp, tp + fn)
    f1 = (
        2 * precision * recall / (precision + recall)
        if precision is not None and recall is not None and (precision + recall) > 0
        else (0.0 if precision is not None and recall is not None else None)
    )
    return {"precision": precision, "recall": recall, "f1": f1, "tp": tp, "fp": fp, "fn": fn}


@dataclass
class SampleResult:
    """Résultat d'appariement pour un échantillon utilisable."""

    sample_id: str
    references: list[ReferenceComment]
    findings: list[PredictedFinding]  # constats actifs (NEW/MODIFIED)
    matched_reference_indexes: set[int] = field(default_factory=set)
    matched_finding_ids: set[str] = field(default_factory=set)
    needs_review: bool | None = None  # étiquette de qualité (tâche « quality estimation »)


def comment_level_metrics(results: Sequence[SampleResult]) -> dict:
    tp = sum(len(r.matched_reference_indexes) for r in results)
    n_refs = sum(len(r.references) for r in results)
    n_findings = sum(len(r.findings) for r in results)
    matched_findings = sum(len(r.matched_finding_ids) for r in results)
    overall = prf(tp=matched_findings, fp=n_findings - matched_findings, fn=n_refs - tp)

    addressable_refs = addressable_matched = 0
    per_category: dict[str, dict[str, int]] = defaultdict(
        lambda: {"references": 0, "matched_references": 0, "findings": 0, "matched_findings": 0}
    )
    for r in results:
        for index, ref in enumerate(r.references):
            hit = index in r.matched_reference_indexes
            per_category[ref.category]["references"] += 1
            per_category[ref.category]["matched_references"] += int(hit)
            if ref.category in AGENT_CAPABILITIES:
                addressable_refs += 1
                addressable_matched += int(hit)
        for finding in r.findings:
            per_category[finding.category]["findings"] += 1
            per_category[finding.category]["matched_findings"] += int(
                finding.finding_id in r.matched_finding_ids
            )

    return {
        "n_samples": len(results),
        "n_reference_comments": n_refs,
        "n_predicted_findings": n_findings,
        "n_matched_pairs": tp,
        "overall": overall,
        "recall_all_references": _ratio(tp, n_refs),
        "recall_addressable_references": _ratio(addressable_matched, addressable_refs),
        "n_addressable_references": addressable_refs,
        "n_addressable_matched_references": addressable_matched,
        "n_non_addressable_references": n_refs - addressable_refs,
        "n_matched_findings": matched_findings,
        "precision_lower_bound": _ratio(matched_findings, n_findings),
        "false_positives": n_findings - matched_findings,
        "false_negatives": n_refs - tp,
        "addressable_false_negatives": addressable_refs - addressable_matched,
        "n_unmatched_references": n_refs - tp,
        "n_unmatched_findings": n_findings - matched_findings,
        "per_category": {
            category: {
                **counts,
                "recall": _ratio(counts["matched_references"], counts["references"]),
                "precision_lower_bound": _ratio(counts["matched_findings"], counts["findings"]),
            }
            for category, counts in sorted(per_category.items())
        },
    }


def _f1(precision: float | None, recall: float | None) -> float | None:
    if precision is None or recall is None:
        return None
    return 2 * precision * recall / (precision + recall) if (precision + recall) > 0 else 0.0


def _class_metrics(
    *, tp: int, fp: int, fn: int, tn: int
) -> dict[str, dict[str, float | int | None]]:
    """Métriques par classe avec support explicite (classe positive = label True)."""
    pos_precision = _ratio(tp, tp + fp)
    pos_recall = _ratio(tp, tp + fn)
    neg_precision = _ratio(tn, tn + fn)  # valeur prédictive négative
    neg_recall = _ratio(tn, tn + fp)  # spécificité
    return {
        "positive": {
            "support": tp + fn,
            "precision": pos_precision,
            "recall": pos_recall,
            "f1": _f1(pos_precision, pos_recall),
            "tp": tp,
            "fn": fn,
        },
        "negative": {
            "support": tn + fp,
            "precision": neg_precision,
            "recall": neg_recall,
            "f1": _f1(neg_precision, neg_recall),
            "tn": tn,
            "fp": fp,
        },
    }


def _baseline_metrics(pairs: Sequence[tuple[bool, bool]], predicted_positive: bool) -> dict:
    labels = [bool(label) for label, _ in pairs]
    n = len(labels)
    positives = sum(labels)
    if predicted_positive:
        tp, fp, fn, tn = positives, n - positives, 0, 0
    else:
        tp, fp, fn, tn = 0, 0, positives, n - positives
    precision = _ratio(tp, tp + fp)
    recall = _ratio(tp, tp + fn)
    denominator = math.sqrt((tp + fp) * (tp + fn) * (tn + fp) * (tn + fn))
    mcc = ((tp * tn) - (fp * fn)) / denominator if denominator else None
    return {
        "prediction": "always_positive" if predicted_positive else "always_negative",
        "confusion": {"tp": tp, "fp": fp, "fn": fn, "tn": tn},
        "accuracy": _ratio(tp + tn, n),
        "precision": precision,
        "recall": recall,
        "f1": _f1(precision, recall),
        "mcc": mcc,
        "prevalence": _ratio(positives, n),
        "flag_rate": _ratio(tp + fp, n),
    }


def quality_estimation_metrics(pairs: Sequence[tuple[bool, bool]]) -> dict:
    """Tâche binaire « ce hunk mérite-t-il un commentaire ? » : (étiquette, prédiction).

    La classe positive est le label réel True (commentaire humain présent). Les métriques par
    classe et leur support sont fournis ; la baseline « toujours positif » est conservée pour
    compatibilité et complétée par « toujours négatif » et « classe majoritaire ».
    """
    tp = sum(1 for y, p in pairs if y and p)
    fp = sum(1 for y, p in pairs if not y and p)
    fn = sum(1 for y, p in pairs if y and not p)
    tn = sum(1 for y, p in pairs if not y and not p)
    n = len(pairs)
    denominator = math.sqrt((tp + fp) * (tp + fn) * (tn + fp) * (tn + fn))
    mcc = ((tp * tn) - (fp * fn)) / denominator if denominator else None
    base = prf(tp, fp, fn)
    prevalence = _ratio(tp + fn, n)
    always_precision = prevalence
    always_f1 = (
        2 * always_precision / (always_precision + 1) if always_precision is not None else None
    )
    per_class = _class_metrics(tp=tp, fp=fp, fn=fn, tn=tn)
    pos_recall = per_class["positive"]["recall"]
    neg_recall = per_class["negative"]["recall"]
    balanced_accuracy = (
        (pos_recall + neg_recall) / 2
        if pos_recall is not None and neg_recall is not None
        else None
    )
    majority_positive = prevalence is not None and prevalence >= 0.5
    always_positive = _baseline_metrics(pairs, True)
    always_negative = _baseline_metrics(pairs, False)
    majority = _baseline_metrics(pairs, majority_positive)
    return {
        "n_samples": n,
        "confusion": {"tp": tp, "fp": fp, "fn": fn, "tn": tn},
        "accuracy": _ratio(tp + tn, n),
        "precision": base["precision"],
        "recall": base["recall"],
        "f1": base["f1"],
        "mcc": mcc,
        "balanced_accuracy": balanced_accuracy,
        "prevalence": prevalence,
        "flag_rate": _ratio(tp + fp, n),
        "per_class": per_class,
        "support": {
            "positive": per_class["positive"]["support"],
            "negative": per_class["negative"]["support"],
        },
        "baseline_always_flag": {"precision": always_precision, "recall": 1.0, "f1": always_f1},
        "baselines": {
            "always_positive": always_positive,
            "always_negative": always_negative,
            "majority_class": {
                **majority,
                "majority_class": "positive" if majority_positive else "negative",
            },
        },
    }


def bootstrap_ci(
    items: Sequence,
    statistic: Callable[[Sequence], float | None],
    n_resamples: int = 1000,
    seed: int = 0,
    alpha: float = 0.05,
) -> dict[str, float | None]:
    """Intervalle de confiance bootstrap (percentile) en rééchantillonnant les échantillons."""
    if not items:
        return {"low": None, "high": None}
    rng = random.Random(seed)
    values = []
    for _ in range(n_resamples):
        resample = [items[rng.randrange(len(items))] for _ in items]
        value = statistic(resample)
        if value is not None:
            values.append(value)
    if not values:
        return {"low": None, "high": None}
    values.sort()
    low = values[int((alpha / 2) * (len(values) - 1))]
    high = values[int((1 - alpha / 2) * (len(values) - 1))]
    return {"low": low, "high": high}
