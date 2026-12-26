"""Couche de présentation pédagogique des résultats d'évaluation persistés.

Ce module ne modifie ni ne recalcule les métriques scientifiques : il expose les valeurs
persistées avec leurs dénominateurs, statuts, formules, graphiques et interprétations
structurées. Les libellés et traductions sont fournis par le frontend (FR/EN/AR).
"""

from __future__ import annotations

import math
from typing import Any

from src.ui.evaluation_access import report_scope

CATEGORY_ORDER = (
    "ref",
    "msg",
    "cls",
    "swebench_static",
    "swebench_diagnosis",
    "swebench_resolution",
)

STATUS_TAXONOMY = (
    "measured_zero",
    "measured",
    "not_applicable",
    "insufficient_data",
    "not_evaluated",
    "in_progress",
    "failed",
    "available",
)

CATEGORY_DEFS: dict[str, dict[str, Any]] = {
    "ref": {
        "id": "ref",
        "task": "ref",
        "title_key": "evaluation.categories.ref.title",
        "description_key": "evaluation.categories.ref.description",
        "objective_key": "evaluation.categories.ref.objective",
        "protocol_key": "ref_code_refinement",
        "dataset": "CodeReviewer — Code Refinement (REF)",
        "limits_keys": [
            "evaluation.limits.ref_syntax_unchanged",
            "evaluation.limits.ref_not_functional",
            "evaluation.limits.ref_reference_not_acceptance",
        ],
    },
    "msg": {
        "id": "msg",
        "task": "msg",
        "title_key": "evaluation.categories.msg.title",
        "description_key": "evaluation.categories.msg.description",
        "objective_key": "evaluation.categories.msg.objective",
        "protocol_key": "msg_comment_generation",
        "dataset": "CodeReviewer — Comment Generation (MSG)",
        "limits_keys": [
            "evaluation.limits.msg_partial_truth",
            "evaluation.limits.msg_lower_bound",
            "evaluation.limits.msg_lexical_matching",
        ],
    },
    "cls": {
        "id": "cls",
        "task": "cls",
        "title_key": "evaluation.categories.cls.title",
        "description_key": "evaluation.categories.cls.description",
        "objective_key": "evaluation.categories.cls.objective",
        "protocol_key": "cls_binary_comment",
        "dataset": "CodeReviewer — Diff Quality Estimation (CLS)",
        "limits_keys": [
            "evaluation.limits.cls_label_semantics",
            "evaluation.limits.cls_static_scope",
            "evaluation.limits.cls_binary_only",
        ],
    },
    "swebench_static": {
        "id": "swebench_static",
        "task": "swebench",
        "title_key": "evaluation.categories.swebench_static.title",
        "description_key": "evaluation.categories.swebench_static.description",
        "objective_key": "evaluation.categories.swebench_static.objective",
        "protocol_key": "swebench_static_harness",
        "dataset": "SWE-bench — sous-ensemble local reproductible",
        "limits_keys": [
            "evaluation.limits.static_separation",
            "evaluation.limits.static_reference_similarity",
            "evaluation.limits.static_small_sample",
        ],
    },
    "swebench_diagnosis": {
        "id": "swebench_diagnosis",
        "task": "swebench",
        "title_key": "evaluation.categories.swebench_diagnosis.title",
        "description_key": "evaluation.categories.swebench_diagnosis.description",
        "objective_key": "evaluation.categories.swebench_diagnosis.objective",
        "protocol_key": "swebench_diagnosis_reverse_forward",
        "dataset": "SWE-bench — scénarios reverse / forward",
        "limits_keys": [
            "evaluation.limits.diagnosis_static_agents",
            "evaluation.limits.diagnosis_not_resolution",
            "evaluation.limits.diagnosis_small_sample",
        ],
    },
    "swebench_resolution": {
        "id": "swebench_resolution",
        "task": "swebench",
        "title_key": "evaluation.categories.swebench_resolution.title",
        "description_key": "evaluation.categories.swebench_resolution.description",
        "objective_key": "evaluation.categories.swebench_resolution.objective",
        "protocol_key": "swebench_patch_generation_resolution",
        "dataset": "SWE-bench — génération de patchs et résolution",
        "limits_keys": [
            "evaluation.limits.resolution_valid_not_resolved",
            "evaluation.limits.resolution_harness_not_requested",
            "evaluation.limits.resolution_small_sample",
        ],
    },
}

_MAIN_METRICS: dict[str, tuple[str, ...]] = {
    "ref": ("valid_refinement_rate", "syntax_valid_rate", "functional_validation"),
    "msg": ("recall_all", "recall_addressable", "precision_lower_bound", "f1_global"),
    "cls": ("f1", "accuracy", "recall", "precision"),
    "swebench_static": (
        "patches_generated",
        "harness_judged",
        "tests_passed_rate_among_judged",
        "confirmed_resolution_rate",
    ),
    "swebench_diagnosis": ("regression_rate", "false_positive_rate", "youden_j"),
    "swebench_resolution": ("valid_patch_rate", "confirmed_resolution_status"),
}

_RATIO_KEYS = {
    "accuracy",
    "precision",
    "recall",
    "f1",
    "balanced_accuracy",
    "prevalence",
    "flag_rate",
    "recall_all",
    "recall_addressable",
    "precision_lower_bound",
    "f1_global",
    "valid_refinement_rate",
    "no_change_rate",
    "syntax_valid_rate",
    "reference_exact_match_rate",
    "generation_rate",
    "application_rate_among_generated",
    "syntax_valid_rate_among_generated",
    "same_files_rate_among_generated",
    "tests_passed_rate_among_judged",
    "confirmed_resolution_rate",
    "valid_patch_rate",
    "regression_rate",
    "false_positive_rate",
    "specificity",
    "reverse_localization_rate",
    "reverse_patch_file_hit_rate",
}
_COUNT_KEYS = {
    "tp",
    "fp",
    "fn",
    "tn",
    "reference_comments",
    "predicted_findings",
    "matched_pairs",
    "addressable_references",
    "non_addressable_references",
    "matched_findings",
    "matched_addressable_references",
    "unmatched_findings",
    "attempts",
    "no_change_count",
    "valid_refinements",
    "syntax_checked_count",
    "syntax_valid_count",
    "functional_tests_executed",
    "instances_loaded",
    "patches_generated",
    "patches_empty",
    "patches_applying_cleanly",
    "patches_syntactically_valid",
    "patches_same_files_as_reference",
    "harness_judged",
    "tests_passed",
    "confirmed_resolutions",
    "instances_evaluated",
    "resolution_instances",
    "generation_success_count",
    "generation_error_count",
}


def _is_num(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _num(value: Any) -> float | int | None:
    return value if _is_num(value) else None


def _count(value: Any) -> int | None:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (int, float)) and math.isfinite(value):
        return int(value)
    return None


def _fmt_for(metric_id: str, fmt: str | None = None) -> str:
    if fmt:
        return fmt
    if metric_id in _COUNT_KEYS:
        return "count"
    if metric_id in _RATIO_KEYS:
        return "percent"
    return "decimal"


def _status_for(
    metric_id: str,
    value: Any,
    *,
    explicit: str | None,
    reason_key: str | None,
    denominator: Any,
    missing_status: str = "not_evaluated",
) -> tuple[str, str | None]:
    if explicit in STATUS_TAXONOMY:
        if explicit in {"measured", "measured_zero"} and _is_num(value) and value == 0:
            return "measured_zero", reason_key
        return explicit, reason_key
    if value is not None:
        if _is_num(value) and value == 0:
            return "measured_zero", reason_key
        return "measured", reason_key
    if _is_num(denominator) and denominator == 0:
        return "not_applicable", reason_key or "evaluation.reasons.zero_denominator"
    if _fmt_for(metric_id) == "count" and metric_id in {"patches_generated", "patches_empty"}:
        return missing_status, reason_key or "evaluation.reasons.not_persisted"
    return missing_status, reason_key or "evaluation.reasons.not_persisted"


def make_metric(
    metric_id: str,
    value: Any,
    *,
    fmt: str | None = None,
    numerator: Any = None,
    denominator: Any = None,
    status: str | None = None,
    reason_key: str | None = None,
    doc_id: str | None = None,
    ci: dict[str, Any] | None = None,
    lower_bound: bool = False,
    caveat_key: str | None = None,
    unit: str | None = None,
) -> dict[str, Any]:
    value = _num(value)
    numerator = _num(numerator)
    denominator = _num(denominator)
    resolved_status, resolved_reason = _status_for(
        metric_id,
        value,
        explicit=status,
        reason_key=reason_key,
        denominator=denominator,
    )
    doc_prefix = f"evaluation.metricDocs.{doc_id}" if doc_id else None
    metric: dict[str, Any] = {
        "id": metric_id,
        "label_key": f"evaluation.metrics.{metric_id}.name",
        "doc_id": doc_id,
        "definition_key": f"{doc_prefix}.definition" if doc_prefix else None,
        "interpretation_key": f"{doc_prefix}.high" if doc_prefix else None,
        "interpretation_low_key": f"{doc_prefix}.low" if doc_prefix else None,
        "limits_key": f"{doc_prefix}.limits" if doc_prefix else None,
        "value": value,
        "format": _fmt_for(metric_id, fmt),
        "unit": unit
        or ("percent" if _fmt_for(metric_id, fmt) == "percent" else _fmt_for(metric_id, fmt)),
        "numerator": numerator,
        "denominator": denominator,
        "status": resolved_status,
        "reason_key": resolved_reason,
        "formula_key": f"evaluation.metrics.{metric_id}.formula",
        "lower_bound": bool(lower_bound),
        "caveat_key": caveat_key,
    }
    if ci and _is_num(ci.get("low")) and _is_num(ci.get("high")):
        metric["confidence_interval"] = {
            "low": float(ci["low"]),
            "high": float(ci["high"]),
        }
    return metric


def _ci_for(data: dict[str, Any], key: str) -> dict[str, Any] | None:
    intervals = data.get("confidence_intervals")
    if not isinstance(intervals, dict):
        return None
    value = intervals.get(key)
    if isinstance(value, dict) and _is_num(value.get("low")) and _is_num(value.get("high")):
        return value
    return None


def _interp(
    code: str,
    params: dict[str, Any] | None = None,
    formats: dict[str, str] | None = None,
) -> dict[str, Any]:
    return {
        "code": code,
        "params": {key: value for key, value in (params or {}).items() if value is not None},
        "formats": formats or {},
    }


def _sample_metric(samples: Any) -> dict[str, str]:
    count = _count(samples) or 0
    if count < 30:
        level = "very_low"
    elif count < 100:
        level = "low"
    else:
        level = "moderate"
    return {"level": level, "count": count}


def category_for(task: str, data: dict[str, Any]) -> str:
    if task in {"cls", "msg", "ref"}:
        return task
    if "generation" in data and "resolution" in data:
        return "swebench_resolution"
    if "counts" in data and "rates" in data and "instances" in data:
        return "swebench_static"
    if "instances" in data and "metrics" in data:
        return "swebench_diagnosis"
    return "swebench_static"


def _record_count(category: str, data: dict[str, Any]) -> int:
    meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
    counts = meta.get("counts") if isinstance(meta.get("counts"), dict) else {}
    if category == "cls":
        metrics = data.get("metrics") if isinstance(data.get("metrics"), dict) else {}
        return (
            _count(
                metrics.get("n_samples") or data.get("n_samples") or len(data.get("samples") or [])
            )
            or 0
        )
    if category == "msg":
        comment = data.get("comment_level") if isinstance(data.get("comment_level"), dict) else {}
        return (
            _count(
                comment.get("n_samples")
                or counts.get("samples_loaded")
                or len(data.get("samples") or [])
            )
            or 0
        )
    if category == "ref":
        metrics = data.get("metrics") if isinstance(data.get("metrics"), dict) else {}
        return (
            _count(
                metrics.get("attempted")
                or counts.get("attempted")
                or len(data.get("samples") or [])
            )
            or 0
        )
    if category == "swebench_static":
        counts_block = data.get("counts") if isinstance(data.get("counts"), dict) else {}
        return _count(counts_block.get("instances_loaded") or len(data.get("instances") or [])) or 0
    if category == "swebench_diagnosis":
        return _count(counts.get("instances_evaluated") or len(data.get("instances") or [])) or 0
    generation = data.get("generation") if isinstance(data.get("generation"), dict) else {}
    return _count(generation.get("n_instances") or len(generation.get("details") or [])) or 0


def _agents_for(
    category: str, data: dict[str, Any]
) -> tuple[str | None, str | None, dict[str, Any]]:
    meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
    if category in {"cls", "msg"}:
        agents = meta.get("agents_evaluated")
        if isinstance(agents, list) and agents:
            return ", ".join(str(agent) for agent in agents), None, {}
        return None, "evaluation.agents.not_declared", {}
    if category == "ref":
        mode = str(meta.get("mode") or "engine")
        key = "evaluation.agents.refLlm" if mode == "llm" else "evaluation.agents.refDeterministic"
        return None, key, {"mode": mode}
    if category == "swebench_diagnosis":
        config = meta.get("config") if isinstance(meta.get("config"), dict) else {}
        agents = config.get("agents")
        if isinstance(agents, list) and agents:
            return ", ".join(str(agent) for agent in agents), None, {}
        return None, "evaluation.agents.not_declared", {}
    model = meta.get("model_name") or "PatchGenerator"
    if category == "swebench_static":
        return str(model), "evaluation.agents.patchGeneratorHarness", {"model": str(model)}
    return str(model), "evaluation.agents.patchGenerator", {"model": str(model)}


def category_metadata(
    category: str,
    data: dict[str, Any],
    report_id: str,
    *,
    report_owners: dict[str, int] | None = None,
) -> dict[str, Any]:
    definition = CATEGORY_DEFS[category]
    meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
    agent, agent_key, agent_params = _agents_for(category, data)
    samples = _record_count(category, data)
    evidence = _sample_metric(samples)
    return {
        "id": category,
        "task": definition["task"],
        "title_key": definition["title_key"],
        "description_key": definition["description_key"],
        "objective_key": definition["objective_key"],
        "protocol_key": definition["protocol_key"],
        "dataset": definition["dataset"],
        "agent": agent,
        "agent_key": agent_key,
        "agent_params": agent_params,
        "sample_count": samples,
        "sample_assessment": evidence,
        "report_id": report_id,
        "scope": report_scope(report_id, report_owners=report_owners),
        "generated_at": meta.get("generated_at"),
        "limits_keys": list(definition["limits_keys"]),
        "evidence_key": f"evaluation.evidence.{evidence['level']}",
    }


def _build_cls(data: dict[str, Any]) -> dict[str, Any]:
    metrics = data.get("metrics") if isinstance(data.get("metrics"), dict) else {}
    confusion = metrics.get("confusion") or data.get("confusion")
    confusion = confusion if isinstance(confusion, dict) else {}
    tp, fp, fn, tn = (_count(confusion.get(k)) for k in ("tp", "fp", "fn", "tn"))
    complete_matrix = all(value is not None for value in (tp, fp, fn, tn))
    n = _count(metrics.get("n_samples") or data.get("n_samples"))
    if n is None and complete_matrix:
        n = tp + fp + fn + tn
    metric_list: list[dict[str, Any]] = [
        make_metric("tp", tp, fmt="count", doc_id="confusion_matrix"),
        make_metric("fp", fp, fmt="count", doc_id="confusion_matrix"),
        make_metric("fn", fn, fmt="count", doc_id="confusion_matrix"),
        make_metric("tn", tn, fmt="count", doc_id="confusion_matrix"),
        make_metric(
            "accuracy",
            metrics.get("accuracy"),
            fmt="percent",
            numerator=(tp + tn) if complete_matrix else None,
            denominator=n,
            doc_id="accuracy",
            ci=_ci_for(data, "accuracy"),
        ),
        make_metric(
            "precision",
            metrics.get("precision"),
            fmt="percent",
            numerator=tp if complete_matrix else None,
            denominator=(tp + fp) if complete_matrix else None,
            doc_id="precision",
            ci=_ci_for(data, "precision"),
        ),
        make_metric(
            "recall",
            metrics.get("recall"),
            fmt="percent",
            numerator=tp if complete_matrix else None,
            denominator=(tp + fn) if complete_matrix else None,
            doc_id="recall",
            ci=_ci_for(data, "recall"),
        ),
        make_metric(
            "f1",
            metrics.get("f1"),
            fmt="percent",
            numerator=(2 * tp) if complete_matrix else None,
            denominator=(2 * tp + fp + fn) if complete_matrix else None,
            doc_id="f1",
            ci=_ci_for(data, "f1"),
        ),
        make_metric(
            "mcc",
            metrics.get("mcc"),
            fmt="decimal",
            numerator=(tp * tn - fp * fn) if complete_matrix else None,
            denominator=(
                math.sqrt((tp + fp) * (tp + fn) * (tn + fp) * (tn + fn))
                if complete_matrix and (tp + fp) * (tp + fn) * (tn + fp) * (tn + fn) > 0
                else 0
                if complete_matrix
                else None
            ),
            doc_id="mcc",
            ci=_ci_for(data, "mcc"),
        ),
        make_metric(
            "balanced_accuracy",
            metrics.get("balanced_accuracy"),
            fmt="percent",
            doc_id="balanced_accuracy",
            reason_key="evaluation.reasons.not_persisted",
        ),
        make_metric(
            "prevalence",
            metrics.get("prevalence"),
            fmt="percent",
            numerator=(tp + fn) if complete_matrix else None,
            denominator=n,
            doc_id="precision",
            ci=_ci_for(data, "prevalence"),
        ),
        make_metric(
            "flag_rate",
            metrics.get("flag_rate"),
            fmt="percent",
            numerator=(tp + fp) if complete_matrix else None,
            denominator=n,
            doc_id="precision",
            ci=_ci_for(data, "flag_rate"),
        ),
        make_metric(
            "macro_f1",
            None,
            status="not_applicable",
            reason_key="evaluation.reasons.binary_only",
            doc_id="macro_f1",
        ),
        make_metric(
            "micro_f1",
            None,
            status="not_applicable",
            reason_key="evaluation.reasons.binary_only",
            doc_id="micro_f1",
        ),
        make_metric(
            "weighted_f1",
            None,
            status="not_applicable",
            reason_key="evaluation.reasons.binary_only",
            doc_id="weighted_f1",
        ),
    ]
    charts: list[dict[str, Any]] = []
    if complete_matrix:
        charts.append(
            {
                "id": "cls_confusion_matrix",
                "type": "confusion_matrix",
                "title_key": "evaluation.charts.cls_confusion_title",
                "description_key": "evaluation.charts.cls_confusion_description",
                "x_label_key": "evaluation.charts.actual_class",
                "y_label_key": "evaluation.charts.predicted_class",
                "legend_key": "evaluation.charts.cls_confusion_legend",
                "explanation_key": "evaluation.charts.cls_confusion_explanation",
                "interpretation_key": "evaluation.charts.cls_confusion_interpretation",
                "status": "available",
                "columns": [
                    {
                        "id": "actual_positive",
                        "label_key": "evaluation.classes.positive_human_comment",
                    },
                    {
                        "id": "actual_negative",
                        "label_key": "evaluation.classes.negative_no_comment",
                    },
                ],
                "rows": [
                    {
                        "id": "predicted_positive",
                        "label_key": "evaluation.classes.predicted_positive",
                        "cells": [
                            {
                                "id": "tp",
                                "label_key": "evaluation.metrics.tp.name",
                                "value": tp,
                                "tone": "correct",
                            },
                            {
                                "id": "fp",
                                "label_key": "evaluation.metrics.fp.name",
                                "value": fp,
                                "tone": "error",
                            },
                        ],
                    },
                    {
                        "id": "predicted_negative",
                        "label_key": "evaluation.classes.predicted_negative",
                        "cells": [
                            {
                                "id": "fn",
                                "label_key": "evaluation.metrics.fn.name",
                                "value": fn,
                                "tone": "error",
                            },
                            {
                                "id": "tn",
                                "label_key": "evaluation.metrics.tn.name",
                                "value": tn,
                                "tone": "correct",
                            },
                        ],
                    },
                ],
            }
        )
    charts.append(
        {
            "id": "cls_metric_bars",
            "type": "bar",
            "title_key": "evaluation.charts.cls_metrics_title",
            "description_key": "evaluation.charts.cls_metrics_description",
            "x_label_key": "evaluation.charts.metric",
            "y_label_key": "evaluation.charts.ratio",
            "legend_key": "evaluation.charts.cls_metrics_legend",
            "explanation_key": "evaluation.charts.cls_metrics_explanation",
            "interpretation_key": "evaluation.charts.cls_metrics_interpretation",
            "status": "available" if _is_num(metrics.get("f1")) else "not_evaluated",
            "items": [
                {
                    "id": metric["id"],
                    "label_key": metric["label_key"],
                    "value": metric["value"],
                    "format": "percent",
                    "status": metric["status"],
                }
                for metric in metric_list
                if metric["id"] in {"accuracy", "precision", "recall", "f1"}
            ],
        }
    )
    if complete_matrix:
        charts.append(
            {
                "id": "cls_prediction_distribution",
                "type": "bar",
                "title_key": "evaluation.charts.cls_distribution_title",
                "description_key": "evaluation.charts.cls_distribution_description",
                "x_label_key": "evaluation.charts.count",
                "y_label_key": "evaluation.charts.samples",
                "legend_key": "evaluation.charts.cls_distribution_legend",
                "explanation_key": "evaluation.charts.cls_distribution_explanation",
                "interpretation_key": "evaluation.charts.cls_distribution_interpretation",
                "status": "available",
                "items": [
                    {
                        "id": "actual_positive",
                        "label_key": "evaluation.classes.actual_positive",
                        "value": tp + fn,
                        "format": "count",
                        "status": "measured_zero" if tp + fn == 0 else "measured",
                    },
                    {
                        "id": "actual_negative",
                        "label_key": "evaluation.classes.actual_negative",
                        "value": fp + tn,
                        "format": "count",
                        "status": "measured_zero" if fp + tn == 0 else "measured",
                    },
                    {
                        "id": "predicted_positive",
                        "label_key": "evaluation.classes.predicted_positive",
                        "value": tp + fp,
                        "format": "count",
                        "status": "measured_zero" if tp + fp == 0 else "measured",
                    },
                    {
                        "id": "predicted_negative",
                        "label_key": "evaluation.classes.predicted_negative",
                        "value": fn + tn,
                        "format": "count",
                        "status": "measured_zero" if fn + tn == 0 else "measured",
                    },
                ],
            }
        )

    baseline = data.get("baselines") if isinstance(data.get("baselines"), dict) else {}
    always = (
        baseline.get("always_positive")
        or baseline.get("always_flag")
        or metrics.get("baseline_always_flag")
    )
    if not isinstance(always, dict):
        always = (
            data.get("baseline_always_flag")
            if isinstance(data.get("baseline_always_flag"), dict)
            else {}
        )
    baseline_f1 = _num(always.get("f1"))
    f1 = _num(metrics.get("f1"))
    accuracy = _num(metrics.get("accuracy"))
    precision = _num(metrics.get("precision"))
    recall = _num(metrics.get("recall"))
    balanced = _num(metrics.get("balanced_accuracy"))
    mcc = _num(metrics.get("mcc"))
    samples = n or 0

    strengths: list[dict[str, Any]] = []
    improvements: list[dict[str, Any]] = []
    anomalies: list[dict[str, Any]] = []
    if tp is not None and tp > 0:
        strengths.append(
            _interp("evaluation.interpretations.cls_tp_found", {"tp": tp}, {"tp": "count"})
        )
    if _is_num(balanced) and balanced > 0.5 and samples >= 30:
        strengths.append(
            _interp(
                "evaluation.interpretations.cls_balanced_above_chance",
                {"balanced": balanced, "samples": samples},
                {"balanced": "percent", "samples": "count"},
            )
        )
    if _is_num(f1) and _is_num(baseline_f1) and f1 > baseline_f1:
        strengths.append(
            _interp(
                "evaluation.interpretations.cls_beats_baseline",
                {"f1": f1, "baseline": baseline_f1},
                {"f1": "percent", "baseline": "percent"},
            )
        )
    if fn is not None and fn > 0:
        improvements.append(
            _interp(
                "evaluation.interpretations.cls_false_negatives",
                {"fn": fn, "positives": (tp or 0) + fn, "recall": recall},
                {"fn": "count", "positives": "count", "recall": "percent"},
            )
        )
    if fp is not None and fp > 0:
        improvements.append(
            _interp(
                "evaluation.interpretations.cls_false_positives",
                {"fp": fp, "predicted": (tp or 0) + fp, "precision": precision},
                {"fp": "count", "predicted": "count", "precision": "percent"},
            )
        )
    if _is_num(f1) and _is_num(baseline_f1) and f1 < baseline_f1:
        improvements.append(
            _interp(
                "evaluation.interpretations.cls_below_baseline",
                {"f1": f1, "baseline": baseline_f1},
                {"f1": "percent", "baseline": "percent"},
            )
        )
    if _is_num(mcc) and mcc < 0:
        anomalies.append(
            _interp("evaluation.interpretations.cls_mcc_negative", {"mcc": mcc}, {"mcc": "decimal"})
        )
    if complete_matrix and n and (tp + fp) * (tp + fn) * (tn + fp) * (tn + fn) == 0:
        anomalies.append(_interp("evaluation.interpretations.denominator_zero_mcc"))

    summary = _interp(
        "evaluation.interpretations.cls_summary",
        {
            "samples": samples,
            "f1": f1,
            "accuracy": accuracy,
            "recall": recall,
            "precision": precision,
        },
        {
            "samples": "count",
            "f1": "percent",
            "accuracy": "percent",
            "recall": "percent",
            "precision": "percent",
        },
    )
    limits = [_interp(key) for key in CATEGORY_DEFS["cls"]["limits_keys"]]
    limits.append(
        _interp(
            "evaluation.interpretations.sample_size_limit",
            {"samples": samples},
            {"samples": "count"},
        )
    )
    if complete_matrix and data.get("confidence_intervals"):
        limits.append(_interp("evaluation.interpretations.bootstrap_limit"))
    return {
        "metrics": metric_list,
        "charts": charts,
        "strengths": strengths,
        "improvements": improvements,
        "anomalies": anomalies,
        "summary": summary,
        "limits": limits,
        "missing_data": _missing_from_metrics(metric_list),
    }


def _build_msg(data: dict[str, Any]) -> dict[str, Any]:
    comment = data.get("comment_level") if isinstance(data.get("comment_level"), dict) else {}
    overall = comment.get("overall") if isinstance(comment.get("overall"), dict) else {}
    per_category = (
        comment.get("per_category") if isinstance(comment.get("per_category"), dict) else {}
    )
    diagnostics = (
        data.get("matching_diagnostics")
        if isinstance(data.get("matching_diagnostics"), dict)
        else {}
    )
    diag_global = diagnostics.get("global") if isinstance(diagnostics.get("global"), dict) else {}

    refs = _count(comment.get("n_reference_comments"))
    findings = _count(comment.get("n_predicted_findings"))
    pairs = _count(comment.get("n_matched_pairs"))
    addressable = _count(comment.get("n_addressable_references"))
    non_addressable = _count(comment.get("n_non_addressable_references"))
    matched_findings = _count(comment.get("n_matched_findings"))
    if matched_findings is None:
        matched_findings = _count(overall.get("tp"))
    matched_addressable = _count(comment.get("n_addressable_matched_references"))
    unmatched_findings = _count(comment.get("n_unmatched_findings"))
    if unmatched_findings is None:
        unmatched_findings = _count(comment.get("false_positives"))
    tp = _count(overall.get("tp"))
    matcher = matched_findings if matched_findings is not None else tp
    precision = _num(comment.get("precision_lower_bound"))
    if precision is None:
        precision = _num(overall.get("precision"))
    recall_all = _num(comment.get("recall_all_references"))
    if recall_all is None:
        recall_all = _num(overall.get("recall"))
    recall_addressable = _num(comment.get("recall_addressable_references"))
    f1_global = _num(overall.get("f1"))
    if f1_global is None:
        f1_global = _num(comment.get("f1"))

    f1_num = None
    f1_den = None
    if (
        all(_is_num(value) for value in (matcher, refs, findings, tp))
        and findings
        and refs
        and matcher is not None
        and tp is not None
    ):
        numerator = 2 * matcher * tp
        denominator = matcher * refs + findings * tp
        if denominator > 0:
            f1_num, f1_den = numerator, denominator

    metric_list = [
        make_metric("reference_comments", refs, fmt="count"),
        make_metric("predicted_findings", findings, fmt="count"),
        make_metric("matched_pairs", pairs, fmt="count"),
        make_metric("addressable_references", addressable, fmt="count"),
        make_metric("non_addressable_references", non_addressable, fmt="count"),
        make_metric("matched_findings", matched_findings, fmt="count"),
        make_metric("matched_addressable_references", matched_addressable, fmt="count"),
        make_metric(
            "unmatched_findings",
            unmatched_findings,
            fmt="count",
            lower_bound=True,
            doc_id="precision",
            caveat_key="evaluation.reasons.unmatched_not_false_positive",
        ),
        make_metric(
            "recall_all",
            recall_all,
            fmt="percent",
            numerator=tp,
            denominator=refs,
            doc_id="recall",
            ci=_ci_for(data, "recall_all_references"),
        ),
        make_metric(
            "recall_addressable",
            recall_addressable,
            fmt="percent",
            numerator=matched_addressable,
            denominator=addressable,
            doc_id="recall",
        ),
        make_metric(
            "precision_lower_bound",
            precision,
            fmt="percent",
            numerator=matcher,
            denominator=findings,
            doc_id="precision",
            lower_bound=True,
            ci=_ci_for(data, "precision_lower_bound"),
            caveat_key="evaluation.reasons.unmatched_not_false_positive",
        ),
        make_metric(
            "f1_global",
            f1_global,
            fmt="percent",
            numerator=f1_num,
            denominator=f1_den,
            doc_id="f1",
            lower_bound=True,
        ),
    ]
    category_items: list[dict[str, Any]] = []
    if per_category:
        for name, values in per_category.items():
            if not isinstance(values, dict):
                continue
            category_items.append(
                {
                    "category": str(name),
                    "references": _count(values.get("references")),
                    "matched_references": _count(values.get("matched_references")),
                    "findings": _count(values.get("findings")),
                    "matched_findings": _count(values.get("matched_findings")),
                    "recall": _num(values.get("recall")),
                    "precision_lower_bound": _num(values.get("precision_lower_bound")),
                }
            )
    charts: list[dict[str, Any]] = [
        {
            "id": "msg_counts",
            "type": "bar",
            "title_key": "evaluation.charts.msg_counts_title",
            "description_key": "evaluation.charts.msg_counts_description",
            "x_label_key": "evaluation.charts.count",
            "y_label_key": "evaluation.charts.items",
            "legend_key": "evaluation.charts.msg_counts_legend",
            "explanation_key": "evaluation.charts.msg_counts_explanation",
            "interpretation_key": "evaluation.charts.msg_counts_interpretation",
            "status": "available",
            "items": [
                {
                    "id": "reference_comments",
                    "label_key": "evaluation.metrics.reference_comments.name",
                    "value": refs,
                    "format": "count",
                    "status": "measured_zero" if refs == 0 else "measured",
                },
                {
                    "id": "predicted_findings",
                    "label_key": "evaluation.metrics.predicted_findings.name",
                    "value": findings,
                    "format": "count",
                    "status": "measured_zero" if findings == 0 else "measured",
                },
                {
                    "id": "matched_pairs",
                    "label_key": "evaluation.metrics.matched_pairs.name",
                    "value": pairs,
                    "format": "count",
                    "status": "measured_zero" if pairs == 0 else "measured",
                },
                {
                    "id": "addressable_references",
                    "label_key": "evaluation.metrics.addressable_references.name",
                    "value": addressable,
                    "format": "count",
                    "status": "measured_zero" if addressable == 0 else "measured",
                },
                {
                    "id": "non_addressable_references",
                    "label_key": "evaluation.metrics.non_addressable_references.name",
                    "value": non_addressable,
                    "format": "count",
                    "status": "measured_zero" if non_addressable == 0 else "measured",
                },
            ],
        },
        {
            "id": "msg_rates",
            "type": "bar",
            "title_key": "evaluation.charts.msg_rates_title",
            "description_key": "evaluation.charts.msg_rates_description",
            "x_label_key": "evaluation.charts.ratio",
            "y_label_key": "evaluation.charts.items",
            "legend_key": "evaluation.charts.msg_rates_legend",
            "explanation_key": "evaluation.charts.msg_rates_explanation",
            "interpretation_key": "evaluation.charts.msg_rates_interpretation",
            "status": "available",
            "items": [
                {
                    "id": "recall_all",
                    "label_key": "evaluation.metrics.recall_all.name",
                    "value": recall_all,
                    "format": "percent",
                    "status": "measured_zero" if recall_all == 0 else "measured",
                },
                {
                    "id": "recall_addressable",
                    "label_key": "evaluation.metrics.recall_addressable.name",
                    "value": recall_addressable,
                    "format": "percent",
                    "status": "measured_zero"
                    if recall_addressable == 0
                    else "measured"
                    if recall_addressable is not None
                    else "not_applicable",
                },
                {
                    "id": "precision_lower_bound",
                    "label_key": "evaluation.metrics.precision_lower_bound.name",
                    "value": precision,
                    "format": "percent",
                    "status": "measured_zero"
                    if precision == 0
                    else "measured"
                    if precision is not None
                    else "not_applicable",
                },
                {
                    "id": "f1_global",
                    "label_key": "evaluation.metrics.f1_global.name",
                    "value": f1_global,
                    "format": "percent",
                    "status": "measured_zero"
                    if f1_global == 0
                    else "measured"
                    if f1_global is not None
                    else "not_applicable",
                },
            ],
        },
    ]
    if category_items:
        charts.append(
            {
                "id": "msg_categories",
                "type": "table",
                "title_key": "evaluation.charts.msg_categories_title",
                "description_key": "evaluation.charts.msg_categories_description",
                "x_label_key": "evaluation.charts.category",
                "y_label_key": "evaluation.charts.metric",
                "legend_key": "evaluation.charts.msg_categories_legend",
                "explanation_key": "evaluation.charts.msg_categories_explanation",
                "interpretation_key": "evaluation.charts.msg_categories_interpretation",
                "status": "available",
                "columns": [
                    {"id": "category", "label_key": "evaluation.charts.category"},
                    {
                        "id": "references",
                        "label_key": "evaluation.metrics.reference_comments.name",
                        "format": "count",
                    },
                    {
                        "id": "matched_references",
                        "label_key": "evaluation.metrics.matched_pairs.name",
                        "format": "count",
                    },
                    {
                        "id": "findings",
                        "label_key": "evaluation.metrics.predicted_findings.name",
                        "format": "count",
                    },
                    {
                        "id": "matched_findings",
                        "label_key": "evaluation.metrics.matched_findings.name",
                        "format": "count",
                    },
                    {
                        "id": "recall",
                        "label_key": "evaluation.metrics.recall_all.name",
                        "format": "percent",
                    },
                    {
                        "id": "precision_lower_bound",
                        "label_key": "evaluation.metrics.precision_lower_bound.name",
                        "format": "percent",
                    },
                ],
                "rows": category_items,
            }
        )
    charts.append(
        {
            "id": "msg_matching",
            "type": "bar",
            "title_key": "evaluation.charts.msg_matching_title",
            "description_key": "evaluation.charts.msg_matching_description",
            "x_label_key": "evaluation.charts.count",
            "y_label_key": "evaluation.charts.matching_step",
            "legend_key": "evaluation.charts.msg_matching_legend",
            "explanation_key": "evaluation.charts.msg_matching_explanation",
            "interpretation_key": "evaluation.charts.msg_matching_interpretation",
            "status": "available" if diag_global else "not_evaluated",
            "items": [
                {
                    "id": "association_records",
                    "label_key": "evaluation.charts.association_records",
                    "value": _count(diag_global.get("association_records")),
                    "format": "count",
                },
                {
                    "id": "candidate_pairs",
                    "label_key": "evaluation.charts.candidate_pairs",
                    "value": _count(diag_global.get("candidate_pairs")),
                    "format": "count",
                },
                {
                    "id": "matched_pairs",
                    "label_key": "evaluation.metrics.matched_pairs.name",
                    "value": _count(diag_global.get("matched_pairs")),
                    "format": "count",
                },
                {
                    "id": "rejected_pairs",
                    "label_key": "evaluation.charts.rejected_pairs",
                    "value": _count(diag_global.get("rejected_pairs")),
                    "format": "count",
                },
            ],
        }
    )

    strengths: list[dict[str, Any]] = []
    improvements: list[dict[str, Any]] = []
    anomalies: list[dict[str, Any]] = []
    if pairs and pairs > 0:
        strengths.append(
            _interp(
                "evaluation.interpretations.msg_some_matches",
                {"matched": pairs},
                {"matched": "count"},
            )
        )
    if _is_num(recall_addressable) and recall_addressable > 0:
        strengths.append(
            _interp(
                "evaluation.interpretations.msg_addressable_recall",
                {
                    "recall": recall_addressable,
                    "matched": matched_addressable,
                    "addressable": addressable,
                },
                {"recall": "percent", "matched": "count", "addressable": "count"},
            )
        )
    if unmatched_findings and unmatched_findings > 0:
        improvements.append(
            _interp(
                "evaluation.interpretations.msg_unmatched_findings_warning",
                {"unmatched": unmatched_findings, "findings": findings, "precision": precision},
                {"unmatched": "count", "findings": "count", "precision": "percent"},
            )
        )
        anomalies.append(_interp("evaluation.interpretations.msg_lower_bound_not_exact"))
    if refs and (pairs is None or pairs < refs):
        improvements.append(
            _interp(
                "evaluation.interpretations.msg_unmatched_references",
                {"unmatched": refs - (pairs or 0), "refs": refs, "recall": recall_all},
                {"unmatched": "count", "refs": "count", "recall": "percent"},
            )
        )
    if non_addressable and refs and non_addressable > 0:
        improvements.append(
            _interp(
                "evaluation.interpretations.msg_non_addressable",
                {"non_addressable": non_addressable, "refs": refs},
                {"non_addressable": "count", "refs": "count"},
            )
        )
    if findings and not pairs and (precision == 0):
        anomalies.append(
            _interp(
                "evaluation.interpretations.msg_zero_matches_warning",
                {"findings": findings},
                {"findings": "count"},
            )
        )

    summary = _interp(
        "evaluation.interpretations.msg_summary",
        {
            "refs": refs,
            "findings": findings,
            "matched": pairs,
            "addressable": addressable,
            "non_addressable": non_addressable,
        },
        {
            "refs": "count",
            "findings": "count",
            "matched": "count",
            "addressable": "count",
            "non_addressable": "count",
        },
    )
    limits = [_interp(key) for key in CATEGORY_DEFS["msg"]["limits_keys"]]
    limits.append(
        _interp(
            "evaluation.interpretations.sample_size_limit",
            {"samples": refs or 0},
            {"samples": "count"},
        )
    )
    return {
        "metrics": metric_list,
        "charts": charts,
        "strengths": strengths,
        "improvements": improvements,
        "anomalies": anomalies,
        "summary": summary,
        "limits": limits,
        "missing_data": _missing_from_metrics(metric_list),
    }


def _build_ref(data: dict[str, Any]) -> dict[str, Any]:
    metrics = data.get("metrics") if isinstance(data.get("metrics"), dict) else {}
    meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
    counts = meta.get("counts") if isinstance(meta.get("counts"), dict) else {}
    statuses = counts.get("statuses") if isinstance(counts.get("statuses"), dict) else {}
    dims = (
        data.get("evaluation_dimensions")
        if isinstance(data.get("evaluation_dimensions"), dict)
        else {}
    )
    syntactic = (
        dims.get("syntactic_validity") if isinstance(dims.get("syntactic_validity"), dict) else {}
    )
    syntactic = syntactic or (
        data.get("syntactic_validity") if isinstance(data.get("syntactic_validity"), dict) else {}
    )
    functional = (
        data.get("functional_tests") if isinstance(data.get("functional_tests"), dict) else {}
    )
    functional = functional or (
        dims.get("functional_tests") if isinstance(dims.get("functional_tests"), dict) else {}
    )
    ref_comp = (
        data.get("reference_comparison")
        if isinstance(data.get("reference_comparison"), dict)
        else {}
    )
    ref_comp = ref_comp or (
        dims.get("reference_similarity")
        if isinstance(dims.get("reference_similarity"), dict)
        else {}
    )

    attempts = _count(
        metrics.get("attempted") or counts.get("attempted") or len(data.get("samples") or [])
    )
    no_change = _count(statuses.get("no_change"))
    valid = _count(metrics.get("valid_refinements"))
    valid_rate = _num(metrics.get("valid_refinement_rate"))
    no_change_rate = _num(metrics.get("no_change_rate"))
    checked = _count(counts.get("syntax_checked") or syntactic.get("checked"))
    syntax_valid = _count(counts.get("syntax_valid") or syntactic.get("valid"))
    syntax_rate = _num(metrics.get("syntax_valid_rate"))
    if syntax_rate is None:
        syntax_rate = _num(syntactic.get("rate"))
    functional_executed = _count(metrics.get("functional_tests_executed"))
    if functional_executed is None:
        functional_executed = _count(counts.get("functional_tests_executed"))
    if functional_executed is None:
        functional_executed = _count(functional.get("executed"))
    ref_comparable = _count(ref_comp.get("comparable") or ref_comp.get("samples_with_reference"))
    exact_matches = _count(ref_comp.get("exact_matches"))
    exact_rate = _num(ref_comp.get("exact_match_rate"))
    line_similarity = _num(ref_comp.get("mean_line_similarity"))
    changed_overlap = _num(ref_comp.get("mean_changed_lines_overlap"))
    mode = str(meta.get("mode") or "")
    syntax_warning = (
        "evaluation.reasons.ref_syntax_unchanged"
        if (no_change or 0) > 0
        else "evaluation.reasons.ref_syntax_not_functional"
    )

    metric_list = [
        make_metric("attempts", attempts, fmt="count"),
        make_metric("no_change_count", no_change, fmt="count"),
        make_metric("valid_refinements", valid, fmt="count"),
        make_metric(
            "valid_refinement_rate",
            valid_rate,
            fmt="percent",
            numerator=valid,
            denominator=attempts,
            doc_id="success_rate",
        ),
        make_metric(
            "no_change_rate",
            no_change_rate,
            fmt="percent",
            numerator=no_change,
            denominator=attempts,
            doc_id="success_rate",
        ),
        make_metric("syntax_checked_count", checked, fmt="count"),
        make_metric("syntax_valid_count", syntax_valid, fmt="count"),
        make_metric(
            "syntax_valid_rate",
            syntax_rate,
            fmt="percent",
            numerator=syntax_valid,
            denominator=checked,
            doc_id="syntax_validity",
            caveat_key=syntax_warning,
        ),
        make_metric(
            "functional_tests_executed",
            functional_executed,
            fmt="count",
            doc_id="functional_validity",
            status="measured_zero" if functional_executed == 0 else None,
            reason_key="evaluation.reasons.no_functional_tests",
        ),
        make_metric(
            "functional_validation",
            None,
            status="not_evaluated",
            reason_key="evaluation.reasons.no_functional_tests",
            doc_id="functional_validity",
        ),
        make_metric(
            "reference_acceptance",
            None,
            status="not_evaluated",
            reason_key="evaluation.reasons.not_in_protocol",
            doc_id="reference_acceptance",
        ),
        make_metric(
            "reference_exact_match_rate",
            exact_rate,
            fmt="percent",
            numerator=exact_matches,
            denominator=ref_comparable,
            doc_id="reference_similarity",
        ),
        make_metric(
            "reference_line_similarity",
            line_similarity,
            fmt="decimal",
            denominator=ref_comparable,
            doc_id="reference_similarity",
        ),
        make_metric(
            "reference_changed_overlap",
            changed_overlap,
            fmt="decimal",
            denominator=ref_comparable,
            doc_id="reference_similarity",
        ),
    ]
    status_items = [
        {
            "id": status,
            "label_key": f"evaluation.refStatus.{status}",
            "value": _count(counts.get(status)) or 0,
            "format": "count",
        }
        for status in (
            "ok",
            "no_change",
            "parse_error",
            "invalid_edit",
            "syntax_error",
            "llm_error",
            "budget_exhausted",
            "engine_error",
        )
    ]
    charts: list[dict[str, Any]] = [
        {
            "id": "ref_status_distribution",
            "type": "bar",
            "title_key": "evaluation.charts.ref_status_title",
            "description_key": "evaluation.charts.ref_status_description",
            "x_label_key": "evaluation.charts.count",
            "y_label_key": "evaluation.charts.status",
            "legend_key": "evaluation.charts.ref_status_legend",
            "explanation_key": "evaluation.charts.ref_status_explanation",
            "interpretation_key": "evaluation.charts.ref_status_interpretation",
            "status": "available" if statuses else "not_evaluated",
            "items": status_items,
        },
        {
            "id": "ref_rates",
            "type": "bar",
            "title_key": "evaluation.charts.ref_rates_title",
            "description_key": "evaluation.charts.ref_rates_description",
            "x_label_key": "evaluation.charts.ratio",
            "y_label_key": "evaluation.charts.metric",
            "legend_key": "evaluation.charts.ref_rates_legend",
            "explanation_key": "evaluation.charts.ref_rates_explanation",
            "interpretation_key": "evaluation.charts.ref_rates_interpretation",
            "status": "available"
            if valid_rate is not None or syntax_rate is not None
            else "not_evaluated",
            "items": [
                {
                    "id": "valid_refinement_rate",
                    "label_key": "evaluation.metrics.valid_refinement_rate.name",
                    "value": valid_rate,
                    "format": "percent",
                    "numerator": valid,
                    "denominator": attempts,
                },
                {
                    "id": "no_change_rate",
                    "label_key": "evaluation.metrics.no_change_rate.name",
                    "value": no_change_rate,
                    "format": "percent",
                    "numerator": no_change,
                    "denominator": attempts,
                },
                {
                    "id": "syntax_valid_rate",
                    "label_key": "evaluation.charts.syntax_checked_code",
                    "value": syntax_rate,
                    "format": "percent",
                    "numerator": syntax_valid,
                    "denominator": checked,
                },
            ],
        },
        {
            "id": "ref_reference_comparison",
            "type": "bar",
            "title_key": "evaluation.charts.ref_reference_title",
            "description_key": "evaluation.charts.ref_reference_description",
            "x_label_key": "evaluation.charts.ratio",
            "y_label_key": "evaluation.charts.metric",
            "legend_key": "evaluation.charts.ref_reference_legend",
            "explanation_key": "evaluation.charts.ref_reference_explanation",
            "interpretation_key": "evaluation.charts.ref_reference_interpretation"
            if not no_change
            else "evaluation.charts.ref_reference_unchanged_interpretation",
            "status": "available" if ref_comp else "not_evaluated",
            "items": [
                {
                    "id": "reference_exact_match_rate",
                    "label_key": "evaluation.metrics.reference_exact_match_rate.name",
                    "value": exact_rate,
                    "format": "percent",
                },
                {
                    "id": "reference_line_similarity",
                    "label_key": "evaluation.metrics.reference_line_similarity.name",
                    "value": line_similarity,
                    "format": "decimal",
                },
                {
                    "id": "reference_changed_overlap",
                    "label_key": "evaluation.metrics.reference_changed_overlap.name",
                    "value": changed_overlap,
                    "format": "decimal",
                },
            ],
        },
    ]

    strengths: list[dict[str, Any]] = []
    improvements: list[dict[str, Any]] = []
    anomalies: list[dict[str, Any]] = []
    if valid and valid > 0:
        strengths.append(
            _interp(
                "evaluation.interpretations.ref_valid_present",
                {"valid": valid, "attempts": attempts},
                {"valid": "count", "attempts": "count"},
            )
        )
    if attempts and no_change == attempts:
        improvements.append(
            _interp(
                "evaluation.interpretations.ref_all_no_change",
                {"attempts": attempts},
                {"attempts": "count"},
            )
        )
    elif valid == 0:
        improvements.append(
            _interp(
                "evaluation.interpretations.ref_no_valid",
                {"attempts": attempts},
                {"attempts": "count"},
            )
        )
    if functional_executed == 0:
        improvements.append(_interp("evaluation.interpretations.ref_no_functional"))
    if "reference_acceptance" not in data and not data.get("accepted_by_reference"):
        improvements.append(
            _interp("evaluation.interpretations.ref_reference_acceptance_unavailable")
        )
    if (no_change or 0) > 0 and (checked or 0) > 0:
        anomalies.append(
            _interp(
                "evaluation.interpretations.ref_syntax_unchanged_warning",
                {"no_change": no_change, "attempts": attempts, "syntax_rate": syntax_rate},
                {"no_change": "count", "attempts": "count", "syntax_rate": "percent"},
            )
        )
    if (
        _is_num(line_similarity)
        and line_similarity >= 0.9
        and (changed_overlap == 0 or no_change == attempts)
    ):
        anomalies.append(
            _interp(
                "evaluation.interpretations.ref_similarity_inflated",
                {"similarity": line_similarity, "overlap": changed_overlap},
                {"similarity": "decimal", "overlap": "decimal"},
            )
        )
    if mode == "llm" and attempts and attempts < 30:
        anomalies.append(
            _interp(
                "evaluation.interpretations.ref_llm_small_sample",
                {"attempts": attempts},
                {"attempts": "count"},
            )
        )

    summary = _interp(
        "evaluation.interpretations.ref_summary",
        {
            "attempts": attempts,
            "valid": valid,
            "no_change": no_change,
            "syntax_rate": syntax_rate,
            "functional": functional_executed,
        },
        {
            "attempts": "count",
            "valid": "count",
            "no_change": "count",
            "syntax_rate": "percent",
            "functional": "count",
        },
    )
    limits = [_interp(key) for key in CATEGORY_DEFS["ref"]["limits_keys"]]
    limits.extend(
        [
            _interp("evaluation.interpretations.ref_deterministic_limit", {"mode": mode}),
            _interp(
                "evaluation.interpretations.sample_size_limit",
                {"samples": attempts or 0},
                {"samples": "count"},
            ),
        ]
    )
    if mode == "llm":
        limits.append(
            _interp(
                "evaluation.interpretations.ref_llm_small_sample",
                {"attempts": attempts},
                {"attempts": "count"},
            )
        )
    return {
        "metrics": metric_list,
        "charts": charts,
        "strengths": strengths,
        "improvements": improvements,
        "anomalies": anomalies,
        "summary": summary,
        "limits": limits,
        "missing_data": _missing_from_metrics(metric_list),
    }


def _build_swebench_static(data: dict[str, Any]) -> dict[str, Any]:
    meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
    counts = data.get("counts") if isinstance(data.get("counts"), dict) else {}
    rates = data.get("rates") if isinstance(data.get("rates"), dict) else {}
    validation = data.get("validation") if isinstance(data.get("validation"), dict) else {}
    v_counts = validation.get("counts") if isinstance(validation.get("counts"), dict) else {}
    v_denoms = (
        validation.get("denominators") if isinstance(validation.get("denominators"), dict) else {}
    )
    v_rates = validation.get("rates") if isinstance(validation.get("rates"), dict) else {}
    harness = meta.get("harness") if isinstance(meta.get("harness"), dict) else {}
    instances = data.get("instances") if isinstance(data.get("instances"), list) else []
    harness_evaluated = harness.get("status") == "evaluated" or any(
        isinstance(v_counts.get(k), (int, float)) and v_counts.get(k) > 0
        for k in ("tests_executed", "tests_passed", "tests_failed")
    )

    loaded = _count(
        counts.get("instances_loaded")
        if counts.get("instances_loaded") is not None
        else len(instances)
    )
    generated = _count(counts.get("patches_generated"))
    empty = _count(counts.get("patches_empty"))
    applied = _count(counts.get("patches_applying_cleanly"))
    syntax_valid = _count(counts.get("patches_syntactically_valid"))
    same_files = _count(counts.get("patches_same_files_as_reference"))
    judged = _count(harness.get("harness_judged"))
    if judged is None:
        judged = _count(v_denoms.get("judged_by_harness"))
    if judged is None:
        judged = _count(v_counts.get("tests_executed"))
    tests_passed = _count(v_counts.get("tests_passed"))
    tests_failed = _count(v_counts.get("tests_failed"))
    confirmed = _count(harness.get("confirmed_resolutions"))
    if confirmed is None:
        confirmed = _count(v_counts.get("resolved_confirmed"))
    if confirmed is None and harness_evaluated:
        confirmed = _count(counts.get("confirmed_resolutions"))
    not_judged = _count(counts.get("instances_not_evaluated_by_harness"))
    if not_judged is None and loaded is not None and judged is not None:
        not_judged = max(0, loaded - judged)

    generation_rate = _num(rates.get("generation_rate"))
    application_rate = _num(rates.get("applies_cleanly_rate_among_generated"))
    if application_rate is None:
        application_rate = _num(v_rates.get("application_rate_among_generated"))
    syntax_rate = _num(rates.get("syntax_valid_rate_among_generated"))
    if syntax_rate is None:
        syntax_rate = _num(v_rates.get("syntax_valid_rate_among_applicable"))
    same_files_rate = _num(rates.get("same_files_rate_among_generated"))
    tests_rate = _num(v_rates.get("tests_passed_rate_among_judged"))
    resolution_rate = _num(v_rates.get("official_resolution_rate_among_submitted"))
    if resolution_rate is None and harness_evaluated and confirmed is not None and loaded:
        resolution_rate = confirmed / loaded if loaded else None

    metrics_list = [
        make_metric("instances_loaded", loaded, fmt="count"),
        make_metric(
            "patches_generated", generated, fmt="count", numerator=generated, denominator=loaded
        ),
        make_metric(
            "generation_rate",
            generation_rate,
            fmt="percent",
            numerator=generated,
            denominator=loaded,
            doc_id="success_rate",
        ),
        make_metric("patches_empty", empty, fmt="count"),
        make_metric(
            "patches_applying_cleanly",
            applied,
            fmt="count",
            numerator=applied,
            denominator=generated,
        ),
        make_metric(
            "application_rate_among_generated",
            application_rate,
            fmt="percent",
            numerator=applied,
            denominator=generated,
            doc_id="applicable_patch_rate",
        ),
        make_metric(
            "patches_syntactically_valid",
            syntax_valid,
            fmt="count",
            numerator=syntax_valid,
            denominator=generated,
        ),
        make_metric(
            "syntax_valid_rate_among_generated",
            syntax_rate,
            fmt="percent",
            numerator=syntax_valid,
            denominator=generated,
            doc_id="syntax_validity",
        ),
        make_metric(
            "patches_same_files_as_reference",
            same_files,
            fmt="count",
            numerator=same_files,
            denominator=generated,
        ),
        make_metric(
            "same_files_rate_among_generated",
            same_files_rate,
            fmt="percent",
            numerator=same_files,
            denominator=generated,
            doc_id="reference_similarity",
        ),
        make_metric(
            "harness_judged",
            judged if harness_evaluated else None,
            fmt="count",
            status=None if harness_evaluated else "not_evaluated",
            reason_key=None if harness_evaluated else "evaluation.reasons.harness_not_evaluated",
            numerator=judged if harness_evaluated else None,
            denominator=loaded,
            doc_id="confirmed_resolution_rate",
        ),
        make_metric(
            "tests_passed",
            tests_passed if harness_evaluated else None,
            fmt="count",
            status=None if harness_evaluated else "not_evaluated",
            reason_key=None if harness_evaluated else "evaluation.reasons.harness_not_evaluated",
            numerator=tests_passed if harness_evaluated else None,
            denominator=judged if harness_evaluated else None,
            doc_id="confirmed_resolution_rate",
        ),
        make_metric(
            "tests_passed_rate_among_judged",
            tests_rate if harness_evaluated else None,
            fmt="percent",
            status=None if harness_evaluated else "not_evaluated",
            reason_key=None if harness_evaluated else "evaluation.reasons.harness_not_evaluated",
            numerator=tests_passed if harness_evaluated else None,
            denominator=judged if harness_evaluated else None,
            doc_id="success_rate",
        ),
        make_metric(
            "confirmed_resolutions",
            confirmed if harness_evaluated else None,
            fmt="count",
            status=None if harness_evaluated else "not_evaluated",
            reason_key=None if harness_evaluated else "evaluation.reasons.harness_not_evaluated",
            numerator=confirmed if harness_evaluated else None,
            denominator=loaded if harness_evaluated else None,
            doc_id="confirmed_resolution_rate",
        ),
        make_metric(
            "confirmed_resolution_rate",
            resolution_rate if harness_evaluated else None,
            fmt="percent",
            status=None if harness_evaluated else "not_evaluated",
            reason_key=None if harness_evaluated else "evaluation.reasons.harness_not_evaluated",
            numerator=confirmed if harness_evaluated else None,
            denominator=loaded if harness_evaluated else None,
            lower_bound=False,
            doc_id="confirmed_resolution_rate",
        ),
    ]

    pipeline_steps = [
        {
            "id": "instances_loaded",
            "label_key": "evaluation.metrics.instances_loaded.name",
            "count": loaded,
            "denominator": loaded,
            "status": "measured_zero" if loaded == 0 else "measured",
        },
        {
            "id": "patches_generated",
            "label_key": "evaluation.metrics.patches_generated.name",
            "count": generated,
            "denominator": loaded,
            "status": "measured_zero"
            if generated == 0
            else "measured"
            if generated is not None
            else "not_evaluated",
        },
        {
            "id": "patches_empty",
            "label_key": "evaluation.metrics.patches_empty.name",
            "count": empty,
            "denominator": loaded,
            "status": "measured_zero"
            if empty == 0
            else "measured"
            if empty is not None
            else "not_evaluated",
        },
        {
            "id": "patches_applying_cleanly",
            "label_key": "evaluation.metrics.patches_applying_cleanly.name",
            "count": applied,
            "denominator": generated,
            "status": "measured_zero"
            if applied == 0
            else "measured"
            if applied is not None
            else "not_evaluated",
        },
        {
            "id": "patches_syntactically_valid",
            "label_key": "evaluation.metrics.patches_syntactically_valid.name",
            "count": syntax_valid,
            "denominator": generated,
            "status": "measured_zero"
            if syntax_valid == 0
            else "measured"
            if syntax_valid is not None
            else "not_evaluated",
        },
        {
            "id": "patches_same_files_as_reference",
            "label_key": "evaluation.metrics.patches_same_files_as_reference.name",
            "count": same_files,
            "denominator": generated,
            "status": "measured_zero"
            if same_files == 0
            else "measured"
            if same_files is not None
            else "not_evaluated",
        },
        {
            "id": "harness_judged",
            "label_key": "evaluation.metrics.harness_judged.name",
            "count": judged,
            "denominator": loaded,
            "status": "measured" if harness_evaluated else "not_evaluated",
        },
        {
            "id": "tests_passed",
            "label_key": "evaluation.metrics.tests_passed.name",
            "count": tests_passed,
            "denominator": judged,
            "status": "measured" if harness_evaluated else "not_evaluated",
        },
        {
            "id": "confirmed_resolutions",
            "label_key": "evaluation.metrics.confirmed_resolutions.name",
            "count": confirmed,
            "denominator": loaded,
            "status": "measured" if harness_evaluated else "not_evaluated",
        },
    ]
    charts: list[dict[str, Any]] = [
        {
            "id": "swebench_pipeline",
            "type": "pipeline",
            "title_key": "evaluation.charts.static_pipeline_title",
            "description_key": "evaluation.charts.static_pipeline_description",
            "x_label_key": "evaluation.charts.count",
            "y_label_key": "evaluation.charts.pipeline_step",
            "legend_key": "evaluation.charts.static_pipeline_legend",
            "explanation_key": "evaluation.charts.static_pipeline_explanation",
            "interpretation_key": "evaluation.charts.static_pipeline_interpretation"
            if harness_evaluated
            else "evaluation.charts.static_pipeline_not_evaluated_interpretation",
            "status": "available",
            "steps": pipeline_steps,
        },
        {
            "id": "swebench_instance_status",
            "type": "status_grid",
            "title_key": "evaluation.charts.static_instances_title",
            "description_key": "evaluation.charts.static_instances_description",
            "x_label_key": "evaluation.charts.instance",
            "y_label_key": "evaluation.charts.status",
            "legend_key": "evaluation.charts.static_instances_legend",
            "explanation_key": "evaluation.charts.static_instances_explanation",
            "interpretation_key": "evaluation.charts.static_instances_interpretation",
            "status": "available" if instances else "not_evaluated",
            "columns": [
                {"id": "generation", "label_key": "evaluation.charts.stage_generation"},
                {"id": "application", "label_key": "evaluation.charts.stage_application"},
                {"id": "syntax", "label_key": "evaluation.charts.stage_syntax"},
                {"id": "harness", "label_key": "evaluation.charts.stage_harness"},
                {"id": "resolution", "label_key": "evaluation.charts.stage_resolution"},
            ],
            "rows": [
                {
                    "id": str(item.get("instance_id") or f"instance-{index}"),
                    "cells": [
                        {
                            "id": "generation",
                            "value": str(item.get("generation_status") or "not_evaluated"),
                        },
                        {
                            "id": "application",
                            "value": "applicable"
                            if item.get("applies_cleanly")
                            else (
                                "not_applicable"
                                if not item.get("patch_generated")
                                else "not_applicable"
                            ),
                        },
                        {
                            "id": "syntax",
                            "value": "valid"
                            if item.get("syntax_valid") is True
                            else (
                                "invalid" if item.get("syntax_valid") is False else "not_evaluated"
                            ),
                        },
                        {
                            "id": "harness",
                            "value": "judged"
                            if item.get("harness_validated")
                            else ("not_evaluated" if not harness_evaluated else "not_judged"),
                        },
                        {
                            "id": "resolution",
                            "value": str(item.get("resolution_status") or "not_evaluated"),
                        },
                    ],
                }
                for index, item in enumerate(instances)
                if isinstance(item, dict)
            ],
        },
    ]
    if harness_evaluated:
        charts.append(
            {
                "id": "swebench_rates",
                "type": "bar",
                "title_key": "evaluation.charts.static_rates_title",
                "description_key": "evaluation.charts.static_rates_description",
                "x_label_key": "evaluation.charts.ratio",
                "y_label_key": "evaluation.charts.metric",
                "legend_key": "evaluation.charts.static_rates_legend",
                "explanation_key": "evaluation.charts.static_rates_explanation",
                "interpretation_key": "evaluation.charts.static_rates_interpretation",
                "status": "available",
                "items": [
                    {
                        "id": "generation_rate",
                        "label_key": "evaluation.metrics.generation_rate.name",
                        "value": generation_rate,
                        "format": "percent",
                        "numerator": generated,
                        "denominator": loaded,
                    },
                    {
                        "id": "application_rate_among_generated",
                        "label_key": "evaluation.metrics.application_rate_among_generated.name",
                        "value": application_rate,
                        "format": "percent",
                        "numerator": applied,
                        "denominator": generated,
                    },
                    {
                        "id": "syntax_valid_rate_among_generated",
                        "label_key": "evaluation.metrics.syntax_valid_rate_among_generated.name",
                        "value": syntax_rate,
                        "format": "percent",
                        "numerator": syntax_valid,
                        "denominator": generated,
                    },
                    {
                        "id": "tests_passed_rate_among_judged",
                        "label_key": "evaluation.metrics.tests_passed_rate_among_judged.name",
                        "value": tests_rate,
                        "format": "percent",
                        "numerator": tests_passed,
                        "denominator": judged,
                    },
                    {
                        "id": "confirmed_resolution_rate",
                        "label_key": "evaluation.metrics.confirmed_resolution_rate.name",
                        "value": resolution_rate,
                        "format": "percent",
                        "numerator": confirmed,
                        "denominator": loaded,
                    },
                ],
            }
        )

    strengths: list[dict[str, Any]] = []
    improvements: list[dict[str, Any]] = []
    anomalies: list[dict[str, Any]] = []
    if generated and generated > 0:
        if applied == generated:
            strengths.append(
                _interp(
                    "evaluation.interpretations.static_all_apply",
                    {"generated": generated},
                    {"generated": "count"},
                )
            )
        if syntax_valid == generated:
            strengths.append(
                _interp(
                    "evaluation.interpretations.static_syntax_valid",
                    {"generated": generated},
                    {"generated": "count"},
                )
            )
    if harness_evaluated and confirmed and confirmed > 0:
        strengths.append(
            _interp(
                "evaluation.interpretations.static_confirmed_resolution",
                {"resolved": confirmed, "loaded": loaded},
                {"resolved": "count", "loaded": "count"},
            )
        )
    if empty and empty > 0:
        improvements.append(
            _interp(
                "evaluation.interpretations.static_empty_patches",
                {"empty": empty, "loaded": loaded},
                {"empty": "count", "loaded": "count"},
            )
        )
    if harness_evaluated:
        if tests_failed and tests_failed > 0:
            improvements.append(
                _interp(
                    "evaluation.interpretations.static_tests_failed",
                    {"failed": tests_failed, "judged": judged},
                    {"failed": "count", "judged": "count"},
                )
            )
        if loaded is not None and confirmed is not None and confirmed < loaded:
            improvements.append(
                _interp(
                    "evaluation.interpretations.static_unresolved",
                    {"unresolved": loaded - confirmed, "loaded": loaded},
                    {"unresolved": "count", "loaded": "count"},
                )
            )
        if not_judged and not_judged > 0:
            improvements.append(
                _interp(
                    "evaluation.interpretations.static_not_judged",
                    {"not_judged": not_judged, "loaded": loaded},
                    {"not_judged": "count", "loaded": "count"},
                )
            )
    else:
        improvements.append(_interp("evaluation.interpretations.static_harness_not_evaluated"))
    if harness_evaluated and "toutes les instances restent" in " ".join(
        str(x) for x in (data.get("limitations") or [])
    ):
        anomalies.append(
            _interp(
                "evaluation.interpretations.static_legacy_limitation_corrected",
                {"judged": judged, "resolved": confirmed},
                {"judged": "count", "resolved": "count"},
            )
        )

    summary = _interp(
        "evaluation.interpretations.static_summary",
        {
            "loaded": loaded,
            "generated": generated,
            "judged": judged if harness_evaluated else 0,
            "resolved": confirmed if harness_evaluated else None,
        },
        {"loaded": "count", "generated": "count", "judged": "count", "resolved": "count"},
    )
    if not harness_evaluated:
        summary = _interp(
            "evaluation.interpretations.static_summary_no_harness",
            {"loaded": loaded, "generated": generated},
            {"loaded": "count", "generated": "count"},
        )
    limits = [_interp(key) for key in CATEGORY_DEFS["swebench_static"]["limits_keys"]]
    limits.append(
        _interp(
            "evaluation.interpretations.sample_size_limit",
            {"samples": loaded or 0},
            {"samples": "count"},
        )
    )
    if harness_evaluated:
        limits.append(
            _interp(
                "evaluation.interpretations.static_harness_context",
                {"judged": judged, "resolved": confirmed},
                {"judged": "count", "resolved": "count"},
            )
        )
    else:
        limits.append(_interp("evaluation.interpretations.static_harness_not_evaluated"))
    return {
        "metrics": metrics_list,
        "charts": charts,
        "strengths": strengths,
        "improvements": improvements,
        "anomalies": anomalies,
        "summary": summary,
        "limits": limits,
        "missing_data": _missing_from_metrics(metrics_list),
        "harness_evaluated": harness_evaluated,
        "harness_judged": judged,
        "confirmed_resolutions": confirmed,
    }


def _build_swebench_diagnosis(data: dict[str, Any]) -> dict[str, Any]:
    meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
    metrics = data.get("metrics") if isinstance(data.get("metrics"), dict) else {}
    counts = meta.get("counts") if isinstance(meta.get("counts"), dict) else {}
    instances = data.get("instances") if isinstance(data.get("instances"), list) else []
    usable = _count(counts.get("instances_evaluated") or len(instances))
    reverse_flagged = 0
    forward_flagged = 0
    reverse_localized = 0
    patch_file_hits = 0
    scenario_rows: list[dict[str, Any]] = []
    for index, item in enumerate(instances):
        if not isinstance(item, dict):
            continue
        scenarios = item.get("scenarios") if isinstance(item.get("scenarios"), dict) else {}
        reverse = scenarios.get("reverse") if isinstance(scenarios.get("reverse"), dict) else {}
        forward = scenarios.get("forward") if isinstance(scenarios.get("forward"), dict) else {}
        reverse_flag = bool(reverse.get("flagged"))
        forward_flag = bool(forward.get("flagged"))
        localized = bool(reverse.get("localized"))
        touches = bool(reverse.get("touches_patch_file"))
        reverse_flagged += int(reverse_flag)
        forward_flagged += int(forward_flag)
        reverse_localized += int(localized)
        patch_file_hits += int(touches)
        scenario_rows.append(
            {
                "id": str(item.get("instance_id") or f"instance-{index}"),
                "cells": [
                    {
                        "id": "reverse_flagged",
                        "value": "flagged" if reverse_flag else "not_flagged",
                    },
                    {
                        "id": "forward_flagged",
                        "value": "flagged" if forward_flag else "not_flagged",
                    },
                    {
                        "id": "reverse_localized",
                        "value": "localized" if localized else "not_localized",
                    },
                    {"id": "patch_file_hit", "value": "hit" if touches else "miss"},
                ],
            }
        )
    sensitivity = _num(metrics.get("reverse_flag_rate"))
    fpr = _num(metrics.get("forward_false_alarm_rate"))
    youden = _num(metrics.get("discrimination_youden_j"))
    localization = _num(metrics.get("reverse_localization_rate"))
    file_hit = _num(metrics.get("reverse_patch_file_hit_rate"))
    specificity = None
    if usable:
        specificity = (usable - forward_flagged) / usable
    elif _is_num(fpr):
        specificity = 1 - fpr

    metric_list = [
        make_metric("instances_evaluated", usable, fmt="count"),
        make_metric(
            "regression_rate",
            sensitivity,
            fmt="percent",
            numerator=reverse_flagged if usable else None,
            denominator=usable,
            doc_id="regression_rate",
            ci=_ci_for(data, "reverse_flag_rate"),
        ),
        make_metric(
            "false_positive_rate",
            fpr,
            fmt="percent",
            numerator=forward_flagged if usable else None,
            denominator=usable,
            doc_id="false_positive_rate",
            ci=_ci_for(data, "forward_false_alarm_rate"),
        ),
        make_metric(
            "specificity",
            specificity,
            fmt="percent",
            numerator=(usable - forward_flagged) if usable else None,
            denominator=usable,
            doc_id="specificity",
            reason_key="evaluation.reasons.derived_from_persisted",
        ),
        make_metric(
            "youden_j",
            youden,
            fmt="decimal",
            numerator=(sensitivity - fpr) if _is_num(sensitivity) and _is_num(fpr) else None,
            denominator=1 if _is_num(youden) else None,
            doc_id="youden_j",
        ),
        make_metric(
            "reverse_localization_rate",
            localization,
            fmt="percent",
            numerator=reverse_localized if usable else None,
            denominator=usable,
            doc_id="reverse_localization_rate",
        ),
        make_metric(
            "reverse_patch_file_hit_rate",
            file_hit,
            fmt="percent",
            numerator=patch_file_hits if usable else None,
            denominator=usable,
            doc_id="reverse_patch_file_hit_rate",
        ),
    ]
    charts: list[dict[str, Any]] = [
        {
            "id": "diagnosis_rates",
            "type": "bar",
            "title_key": "evaluation.charts.diagnosis_rates_title",
            "description_key": "evaluation.charts.diagnosis_rates_description",
            "x_label_key": "evaluation.charts.ratio",
            "y_label_key": "evaluation.charts.metric",
            "legend_key": "evaluation.charts.diagnosis_rates_legend",
            "explanation_key": "evaluation.charts.diagnosis_rates_explanation",
            "interpretation_key": "evaluation.charts.diagnosis_rates_interpretation",
            "status": "available",
            "items": [
                {
                    "id": "regression_rate",
                    "label_key": "evaluation.metrics.regression_rate.name",
                    "value": sensitivity,
                    "format": "percent",
                    "numerator": reverse_flagged,
                    "denominator": usable,
                },
                {
                    "id": "false_positive_rate",
                    "label_key": "evaluation.metrics.false_positive_rate.name",
                    "value": fpr,
                    "format": "percent",
                    "numerator": forward_flagged,
                    "denominator": usable,
                },
                {
                    "id": "specificity",
                    "label_key": "evaluation.metrics.specificity.name",
                    "value": specificity,
                    "format": "percent",
                    "numerator": (usable - forward_flagged) if usable else None,
                    "denominator": usable,
                },
                {
                    "id": "reverse_localization_rate",
                    "label_key": "evaluation.metrics.reverse_localization_rate.name",
                    "value": localization,
                    "format": "percent",
                    "numerator": reverse_localized,
                    "denominator": usable,
                },
                {
                    "id": "reverse_patch_file_hit_rate",
                    "label_key": "evaluation.metrics.reverse_patch_file_hit_rate.name",
                    "value": file_hit,
                    "format": "percent",
                    "numerator": patch_file_hits,
                    "denominator": usable,
                },
            ],
        },
        {
            "id": "diagnosis_youden",
            "type": "signed_bar",
            "title_key": "evaluation.charts.diagnosis_youden_title",
            "description_key": "evaluation.charts.diagnosis_youden_description",
            "x_label_key": "evaluation.charts.youden_axis",
            "y_label_key": "evaluation.charts.metric",
            "legend_key": "evaluation.charts.diagnosis_youden_legend",
            "explanation_key": "evaluation.charts.diagnosis_youden_explanation",
            "interpretation_key": "evaluation.charts.diagnosis_youden_negative"
            if _is_num(youden) and youden < 0
            else "evaluation.charts.diagnosis_youden_positive",
            "status": "available" if _is_num(youden) else "not_evaluated",
            "min": -1,
            "max": 1,
            "zero": 0,
            "items": [
                {
                    "id": "youden_j",
                    "label_key": "evaluation.metrics.youden_j.name",
                    "value": youden,
                    "format": "decimal",
                },
            ],
        },
        {
            "id": "diagnosis_scenarios",
            "type": "status_grid",
            "title_key": "evaluation.charts.diagnosis_instances_title",
            "description_key": "evaluation.charts.diagnosis_instances_description",
            "x_label_key": "evaluation.charts.instance",
            "y_label_key": "evaluation.charts.status",
            "legend_key": "evaluation.charts.diagnosis_instances_legend",
            "explanation_key": "evaluation.charts.diagnosis_instances_explanation",
            "interpretation_key": "evaluation.charts.diagnosis_instances_interpretation",
            "status": "available" if scenario_rows else "not_evaluated",
            "columns": [
                {"id": "reverse_flagged", "label_key": "evaluation.charts.reverse_flagged"},
                {"id": "forward_flagged", "label_key": "evaluation.charts.forward_flagged"},
                {"id": "reverse_localized", "label_key": "evaluation.charts.reverse_localized"},
                {"id": "patch_file_hit", "label_key": "evaluation.charts.patch_file_hit"},
            ],
            "rows": scenario_rows,
        },
    ]

    strengths: list[dict[str, Any]] = []
    improvements: list[dict[str, Any]] = []
    anomalies: list[dict[str, Any]] = []
    if _is_num(youden) and youden > 0:
        strengths.append(
            _interp(
                "evaluation.interpretations.diagnosis_positive_youden",
                {"youden": youden},
                {"youden": "decimal"},
            )
        )
    if _is_num(sensitivity) and sensitivity > 0:
        strengths.append(
            _interp(
                "evaluation.interpretations.diagnosis_some_sensitivity",
                {"sensitivity": sensitivity},
                {"sensitivity": "percent"},
            )
        )
    if _is_num(sensitivity) and sensitivity == 0:
        improvements.append(_interp("evaluation.interpretations.diagnosis_zero_sensitivity"))
    if _is_num(fpr) and fpr > 0:
        improvements.append(
            _interp(
                "evaluation.interpretations.diagnosis_false_alarms",
                {"fpr": fpr, "flagged": forward_flagged, "instances": usable},
                {"fpr": "percent", "flagged": "count", "instances": "count"},
            )
        )
    if _is_num(youden) and youden <= 0:
        improvements.append(
            _interp(
                "evaluation.interpretations.diagnosis_insufficient_discrimination",
                {"youden": youden},
                {"youden": "decimal"},
            )
        )
        anomalies.append(
            _interp(
                "evaluation.interpretations.diagnosis_negative_youden",
                {"youden": youden},
                {"youden": "decimal"},
            )
        )
    if (_is_num(localization) and localization == 0) or (_is_num(file_hit) and file_hit == 0):
        improvements.append(
            _interp(
                "evaluation.interpretations.diagnosis_no_localization",
                {"localization": localization, "file_hit": file_hit},
                {"localization": "percent", "file_hit": "percent"},
            )
        )
    anomalies.append(_interp("evaluation.interpretations.diagnosis_not_resolution"))
    summary = _interp(
        "evaluation.interpretations.diagnosis_summary",
        {"instances": usable, "sensitivity": sensitivity, "fpr": fpr, "youden": youden},
        {"instances": "count", "sensitivity": "percent", "fpr": "percent", "youden": "decimal"},
    )
    limits = [_interp(key) for key in CATEGORY_DEFS["swebench_diagnosis"]["limits_keys"]]
    limits.extend(
        [
            _interp("evaluation.interpretations.diagnosis_precision_not_available"),
            _interp(
                "evaluation.interpretations.sample_size_limit",
                {"samples": usable or 0},
                {"samples": "count"},
            ),
        ]
    )
    return {
        "metrics": metric_list,
        "charts": charts,
        "strengths": strengths,
        "improvements": improvements,
        "anomalies": anomalies,
        "summary": summary,
        "limits": limits,
        "missing_data": _missing_from_metrics(metric_list),
    }


def _build_swebench_resolution(data: dict[str, Any]) -> dict[str, Any]:
    generation = data.get("generation") if isinstance(data.get("generation"), dict) else {}
    resolution = data.get("resolution") if isinstance(data.get("resolution"), dict) else {}
    status_counts = (
        generation.get("status_counts") if isinstance(generation.get("status_counts"), dict) else {}
    )
    details = generation.get("details") if isinstance(generation.get("details"), list) else []
    instances = _count(generation.get("n_instances") or len(details))
    success = _count(status_counts.get("ok"))
    error_count = sum(_count(value) or 0 for key, value in status_counts.items() if key != "ok")
    valid_rate = _num(generation.get("valid_patch_rate"))
    resolution_status = str(resolution.get("status") or "not_evaluated")
    evaluated = resolution_status not in {"not_evaluated", "unavailable", ""}
    confirmed = _count(resolution.get("confirmed_resolutions"))
    if confirmed is None:
        confirmed = _count(resolution.get("resolved"))

    metric_list = [
        make_metric("resolution_instances", instances, fmt="count"),
        make_metric(
            "generation_success_count",
            success,
            fmt="count",
            numerator=success,
            denominator=instances,
        ),
        make_metric("generation_error_count", error_count if status_counts else None, fmt="count"),
        make_metric(
            "valid_patch_rate",
            valid_rate,
            fmt="percent",
            numerator=success,
            denominator=instances,
            doc_id="success_rate",
        ),
        make_metric(
            "application_status",
            None,
            status="not_evaluated",
            reason_key="evaluation.reasons.not_in_report",
            doc_id="applicable_patch_rate",
        ),
        make_metric(
            "harness_evaluation",
            None,
            status="measured" if evaluated else "not_evaluated",
            reason_key=None if evaluated else "evaluation.reasons.harness_not_requested",
            doc_id="confirmed_resolution_rate",
        ),
        make_metric(
            "confirmed_resolution_status",
            confirmed if evaluated else None,
            fmt="count",
            status=None if evaluated else "not_evaluated",
            reason_key=None if evaluated else "evaluation.reasons.harness_not_requested",
            numerator=confirmed if evaluated else None,
            denominator=instances if evaluated else None,
            doc_id="confirmed_resolution_rate",
        ),
    ]
    status_items = [
        {
            "id": str(status),
            "label_key": f"evaluation.generationStatus.{status}",
            "value": _count(value),
            "format": "count",
        }
        for status, value in status_counts.items()
    ]
    charts: list[dict[str, Any]] = [
        {
            "id": "resolution_generation_status",
            "type": "bar",
            "title_key": "evaluation.charts.resolution_generation_title",
            "description_key": "evaluation.charts.resolution_generation_description",
            "x_label_key": "evaluation.charts.count",
            "y_label_key": "evaluation.charts.status",
            "legend_key": "evaluation.charts.resolution_generation_legend",
            "explanation_key": "evaluation.charts.resolution_generation_explanation",
            "interpretation_key": "evaluation.charts.resolution_generation_interpretation",
            "status": "available" if status_counts else "not_evaluated",
            "items": status_items,
        },
        {
            "id": "resolution_stages",
            "type": "pipeline",
            "title_key": "evaluation.charts.resolution_stages_title",
            "description_key": "evaluation.charts.resolution_stages_description",
            "x_label_key": "evaluation.charts.count",
            "y_label_key": "evaluation.charts.pipeline_step",
            "legend_key": "evaluation.charts.resolution_stages_legend",
            "explanation_key": "evaluation.charts.resolution_stages_explanation",
            "interpretation_key": "evaluation.charts.resolution_stages_interpretation",
            "status": "available",
            "steps": [
                {
                    "id": "generation_success_count",
                    "label_key": "evaluation.metrics.generation_success_count.name",
                    "count": success,
                    "denominator": instances,
                    "status": "measured_zero"
                    if success == 0
                    else "measured"
                    if success is not None
                    else "not_evaluated",
                },
                {
                    "id": "valid_patch_rate",
                    "label_key": "evaluation.metrics.valid_patch_rate.name",
                    "count": success,
                    "denominator": instances,
                    "status": "measured_zero"
                    if valid_rate == 0
                    else "measured"
                    if valid_rate is not None
                    else "not_evaluated",
                },
                {
                    "id": "application_status",
                    "label_key": "evaluation.metrics.application_status.name",
                    "count": None,
                    "denominator": instances,
                    "status": "not_evaluated",
                },
                {
                    "id": "harness_evaluation",
                    "label_key": "evaluation.metrics.harness_evaluation.name",
                    "count": confirmed if evaluated else None,
                    "denominator": instances,
                    "status": "measured" if evaluated else "not_evaluated",
                },
                {
                    "id": "confirmed_resolution_status",
                    "label_key": "evaluation.metrics.confirmed_resolution_status.name",
                    "count": confirmed if evaluated else None,
                    "denominator": instances,
                    "status": "measured" if evaluated else "not_evaluated",
                },
            ],
        },
    ]

    strengths: list[dict[str, Any]] = []
    improvements: list[dict[str, Any]] = []
    anomalies: list[dict[str, Any]] = []
    if success and success > 0:
        strengths.append(
            _interp(
                "evaluation.interpretations.resolution_generation_success",
                {"success": success, "instances": instances, "rate": valid_rate},
                {"success": "count", "instances": "count", "rate": "percent"},
            )
        )
    if error_count and error_count > 0:
        improvements.append(
            _interp(
                "evaluation.interpretations.resolution_generation_errors",
                {"errors": error_count, "instances": instances},
                {"errors": "count", "instances": "count"},
            )
        )
    if not evaluated:
        improvements.append(_interp("evaluation.interpretations.resolution_harness_not_requested"))
        limits_extra = _interp("evaluation.interpretations.resolution_harness_not_requested")
    else:
        limits_extra = _interp(
            "evaluation.interpretations.resolution_harness_evaluated",
            {"resolved": confirmed, "instances": instances},
            {"resolved": "count", "instances": "count"},
        )
        if confirmed is not None and confirmed > 0:
            strengths.append(
                _interp(
                    "evaluation.interpretations.resolution_confirmed",
                    {"resolved": confirmed, "instances": instances},
                    {"resolved": "count", "instances": "count"},
                )
            )
    if success and success > 0:
        improvements.append(
            _interp(
                "evaluation.interpretations.resolution_valid_not_resolved",
                {"success": success, "instances": instances},
                {"success": "count", "instances": "count"},
            )
        )
    anomalies.append(_interp("evaluation.interpretations.resolution_no_static_comparison"))

    summary = _interp(
        "evaluation.interpretations.resolution_summary"
        if evaluated
        else "evaluation.interpretations.resolution_summary_not_evaluated",
        {"instances": instances, "success": success, "errors": error_count, "resolved": confirmed},
        {"instances": "count", "success": "count", "errors": "count", "resolved": "count"},
    )
    limits = [_interp(key) for key in CATEGORY_DEFS["swebench_resolution"]["limits_keys"]]
    limits.extend(
        [
            limits_extra,
            _interp("evaluation.interpretations.resolution_patch_component"),
            _interp(
                "evaluation.interpretations.sample_size_limit",
                {"samples": instances or 0},
                {"samples": "count"},
            ),
        ]
    )
    return {
        "metrics": metric_list,
        "charts": charts,
        "strengths": strengths,
        "improvements": improvements,
        "anomalies": anomalies,
        "summary": summary,
        "limits": limits,
        "missing_data": _missing_from_metrics(metric_list),
        "resolution_evaluated": evaluated,
    }


def _missing_from_metrics(metrics: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "metric_id": metric["id"],
            "label_key": metric["label_key"],
            "status": metric["status"],
            "reason_key": metric.get("reason_key"),
        }
        for metric in metrics
        if metric["status"]
        in {"not_applicable", "insufficient_data", "not_evaluated", "in_progress", "failed"}
    ]


def _confidence(
    level: str, data_ok: bool, missing: list[dict[str, Any]], sample_count: int
) -> dict[str, Any]:
    reasons: list[dict[str, Any]] = []
    if not data_ok:
        level = "low"
        reasons.append(_interp("evaluation.confidence.no_data"))
    if sample_count < 30:
        level = "low"
        reasons.append(
            _interp(
                "evaluation.confidence.very_small_sample",
                {"samples": sample_count},
                {"samples": "count"},
            )
        )
    elif sample_count < 100:
        reasons.append(
            _interp(
                "evaluation.confidence.small_sample",
                {"samples": sample_count},
                {"samples": "count"},
            )
        )
        if level == "high":
            level = "medium"
    if missing:
        reasons.append(
            _interp(
                "evaluation.confidence.missing_metrics", {"count": len(missing)}, {"count": "count"}
            )
        )
        if level == "high":
            level = "medium"
    if not reasons:
        reasons.append(_interp("evaluation.confidence.adequate_for_protocol"))
    if level not in {"low", "medium", "high"}:
        level = "low"
    return {
        "level": level,
        "label_key": f"evaluation.confidence.level.{level}",
        "reasons": reasons,
    }


def _sample_table(view: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(view, dict):
        return None
    samples = view.get("samples") if isinstance(view.get("samples"), list) else []
    columns_raw = view.get("sample_columns") if isinstance(view.get("sample_columns"), list) else []
    columns: list[dict[str, Any]] = []
    for item in columns_raw:
        if isinstance(item, (list, tuple)) and len(item) >= 2:
            key, _label = str(item[0]), str(item[1])
        elif isinstance(item, dict) and item.get("key"):
            key = str(item["key"])
        else:
            continue
        columns.append({"id": key, "label_key": f"evaluation.sampleColumns.{key}", "fallback": key})
    raw_samples = view.get("raw_samples") if isinstance(view.get("raw_samples"), list) else []
    rows: list[dict[str, Any]] = []
    for index, item in enumerate(samples):
        if not isinstance(item, dict):
            continue
        row = dict(item)
        row["index"] = index
        row["_has_detail"] = bool(raw_samples)
        rows.append(row)
    return {
        "kind": "instance" if view.get("sample_kind") == "instance" else "sample",
        "columns": columns,
        "rows": rows,
        "total": len(rows),
    }


def _protocol_status(category: str, built: dict[str, Any]) -> tuple[str, str]:
    if category == "swebench_resolution" and not built.get("resolution_evaluated"):
        return "completed", "partial_protocol"
    if category == "swebench_static" and not built.get("harness_evaluated"):
        return "completed", "partial_protocol"
    if category in {"swebench_static", "swebench_resolution", "swebench_diagnosis"}:
        return "completed", "complete"
    return "completed", "complete"


def build_presentation(
    task: str,
    report_id: str,
    data: dict[str, Any],
    *,
    view: dict[str, Any] | None = None,
    report_owners: dict[str, int] | None = None,
) -> dict[str, Any]:
    category = category_for(task, data)
    if category == "cls":
        built = _build_cls(data)
    elif category == "msg":
        built = _build_msg(data)
    elif category == "ref":
        built = _build_ref(data)
    elif category == "swebench_diagnosis":
        built = _build_swebench_diagnosis(data)
    elif category == "swebench_resolution":
        built = _build_swebench_resolution(data)
    else:
        built = _build_swebench_static(data)

    meta_info = category_metadata(category, data, report_id, report_owners=report_owners)
    metrics = built["metrics"]
    metric_map = {metric["id"]: metric for metric in metrics}
    sample_count = meta_info["sample_count"]
    missing = built["missing_data"]
    confidence = _confidence("medium", True, missing, sample_count)
    evaluation_status, protocol_status = _protocol_status(category, built)
    if built.get("harness_evaluated") is False and category == "swebench_static":
        execution_status = "succeeded" if sample_count > 0 else "not_evaluated"
    elif category == "swebench_resolution":
        error_metric = metric_map.get("generation_error_count") or {}
        execution_status = "succeeded" if sample_count > 0 else "not_evaluated"
        if _is_num(error_metric.get("value")) and error_metric["value"] > 0:
            execution_status = "partial"
    else:
        execution_status = "succeeded" if sample_count > 0 else "not_evaluated"

    main_metrics = [
        metric_map[metric_id]
        for metric_id in _MAIN_METRICS.get(category, ())
        if metric_id in metric_map
    ]
    presentation = {
        "schema_version": "1.0",
        "category": meta_info,
        "report": {
            "id": report_id,
            "scope": meta_info["scope"],
            "status": "ok",
            "evaluation_status": evaluation_status,
            "execution_status": execution_status,
            "protocol_status": protocol_status,
            "performance_status": "not_assessed_by_threshold",
            "dataset_available": sample_count > 0,
            "generated_at": meta_info["generated_at"],
            "sample_count": sample_count,
        },
        "main_metrics": main_metrics,
        "metrics": metrics,
        "charts": built["charts"] if view is not None else [],
        "analysis": {
            "summary": built["summary"],
            "strengths": built["strengths"],
            "improvements": built["improvements"],
            "anomalies": built["anomalies"],
            "limits": built["limits"],
            "missing_data": missing,
            "confidence": confidence,
        },
        "samples": _sample_table(view),
        "comparison": {
            "category": category,
            "protocol_key": meta_info["protocol_key"],
            "metric_ids": [metric["id"] for metric in metrics],
            "sample_count": sample_count,
            "generated_at": meta_info["generated_at"],
        },
    }
    return presentation


def _metric_by_id(presentation: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        metric["id"]: metric
        for metric in presentation.get("metrics", [])
        if isinstance(metric, dict) and isinstance(metric.get("id"), str)
    }


def compare_views(left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any]:
    """Compare deux rapports uniquement s'ils partagent catégorie, protocole et définitions."""
    left_pres = left.get("presentation") if isinstance(left.get("presentation"), dict) else {}
    right_pres = right.get("presentation") if isinstance(right.get("presentation"), dict) else {}
    left_cat = left_pres.get("category") if isinstance(left_pres.get("category"), dict) else {}
    right_cat = right_pres.get("category") if isinstance(right_pres.get("category"), dict) else {}
    reasons: list[dict[str, Any]] = []
    compatible = True
    if left.get("status") != "ok" or right.get("status") != "ok":
        compatible = False
        reasons.append(_interp("evaluation.interpretations.compare_not_readable"))
    if left_cat.get("id") != right_cat.get("id"):
        compatible = False
        reasons.append(_interp("evaluation.interpretations.compare_different_category"))
    if left_cat.get("protocol_key") != right_cat.get("protocol_key"):
        compatible = False
        reasons.append(_interp("evaluation.interpretations.compare_different_protocol"))
    left_metrics = _metric_by_id(left_pres)
    right_metrics = _metric_by_id(right_pres)
    right_defs = {
        metric.get("id"): metric.get("formula_key")
        for metric in right_pres.get("metrics", [])
        if isinstance(metric, dict)
    }
    definition_mismatch = [
        metric_id
        for metric_id, metric in left_metrics.items()
        if metric_id in right_defs and metric.get("formula_key") != right_defs.get(metric_id)
    ]
    if definition_mismatch:
        compatible = False
        reasons.append(_interp("evaluation.interpretations.compare_different_definitions"))
    rows: list[dict[str, Any]] = []
    if compatible:
        for metric_id, left_metric in left_metrics.items():
            right_metric = right_metrics.get(metric_id)
            if right_metric is None:
                continue
            left_val = left_metric.get("value")
            right_val = right_metric.get("value")
            absolute = None
            relative = None
            note_key = None
            if _is_num(left_val) and _is_num(right_val):
                absolute = right_val - left_val
                if left_val != 0:
                    relative = absolute / abs(left_val)
                else:
                    note_key = "evaluation.reasons.relative_zero_reference"
            else:
                note_key = "evaluation.reasons.value_not_numeric"
            rows.append(
                {
                    "id": metric_id,
                    "label_key": left_metric.get("label_key") or right_metric.get("label_key"),
                    "doc_id": left_metric.get("doc_id") or right_metric.get("doc_id"),
                    "format": left_metric.get("format"),
                    "left": {
                        "value": left_val,
                        "status": left_metric.get("status"),
                        "numerator": left_metric.get("numerator"),
                        "denominator": left_metric.get("denominator"),
                    },
                    "right": {
                        "value": right_val,
                        "status": right_metric.get("status"),
                        "numerator": right_metric.get("numerator"),
                        "denominator": right_metric.get("denominator"),
                    },
                    "absolute_gap": absolute,
                    "relative_gap": relative,
                    "note_key": note_key,
                }
            )
    left_sample = left_pres.get("report", {}).get("sample_count")
    right_sample = right_pres.get("report", {}).get("sample_count")
    warnings: list[dict[str, Any]] = []
    if compatible and left_sample != right_sample:
        warnings.append(
            _interp(
                "evaluation.interpretations.compare_sample_size_warning",
                {"left": left_sample, "right": right_sample},
                {"left": "count", "right": "count"},
            )
        )
    if (
        compatible
        and left_sample is not None
        and right_sample is not None
        and (left_sample < 30 or right_sample < 30)
    ):
        warnings.append(_interp("evaluation.interpretations.compare_small_sample_warning"))
    sample_metrics = [
        metric for metric in left_metrics.values() if metric.get("id") == "specificity"
    ]
    if compatible and sample_metrics:
        reasons.append(_interp("evaluation.interpretations.compare_specificity_note"))
    return {
        "compatible": compatible,
        "reasons": reasons,
        "warnings": warnings,
        "left": {
            "report_id": left.get("report_id"),
            "scope": left_cat.get("scope"),
            "dataset": left_cat.get("dataset"),
            "generated_at": left_pres.get("report", {}).get("generated_at"),
            "sample_count": left_sample,
        },
        "right": {
            "report_id": right.get("report_id"),
            "scope": right_cat.get("scope"),
            "dataset": right_cat.get("dataset"),
            "generated_at": right_pres.get("report", {}).get("generated_at"),
            "sample_count": right_sample,
        },
        "rows": rows,
    }
