"""Tests de la couche de présentation des évaluations (lecture des rapports persistés)."""

from __future__ import annotations

import math

from src.ui.benchmarks import build_task_view
from src.ui.evaluation_presentation import (
    CATEGORY_ORDER,
    STATUS_TAXONOMY,
    build_presentation,
    compare_views,
    make_metric,
)


def _present(task: str, report_id: str, data: dict, *, with_view: bool = True) -> dict:
    samples = data.get("samples")
    if not isinstance(samples, list):
        samples = data.get("instances") if isinstance(data.get("instances"), list) else []
    view = (
        {
            "samples": samples,
            "sample_columns": [],
            "raw_samples": samples,
            "sample_kind": "instance" if task == "swebench" else "échantillon",
        }
        if with_view
        else None
    )
    return build_presentation(task, report_id, data, view=view)


def _codes(items: list[dict]) -> list[str]:
    return [item.get("code") for item in items]


def _cls_payload(
    *,
    tp: int = 16,
    fp: int = 20,
    fn: int = 88,
    tn: int = 76,
    n_samples: int | None = None,
    values: dict | None = None,
    generated_at: str = "2026-12-25T12:00:00+00:00",
) -> dict:
    n = n_samples if n_samples is not None else tp + fp + fn + tn
    metrics = {
        "n_samples": n,
        "confusion": {"tp": tp, "fp": fp, "fn": fn, "tn": tn},
        "accuracy": 0.46,
        "precision": 0.4444,
        "recall": 0.1538,
        "f1": 0.2286,
        "mcc": -0.0709,
        "balanced_accuracy": None,
        "prevalence": 0.52,
        "flag_rate": 0.18,
    }
    metrics.update(values or {})
    return {
        "meta": {
            "benchmark": "CodeReviewer-CLS",
            "generated_at": generated_at,
            "agents_evaluated": ["SecurityAgent", "TechnicalDebtAgent"],
            "counts": {"samples_evaluated": n},
        },
        "metrics": metrics,
        "confidence_intervals": {
            "accuracy": {"low": 0.39, "high": 0.53},
            "recall": {"low": 0.09, "high": 0.23},
        },
        "samples": [
            {"sample_id": "cls-1", "label": "comment", "prediction": "comment"},
            {"sample_id": "cls-2", "label": "no_comment", "prediction": "no_comment"},
        ],
    }


def _msg_payload(*, findings: int = 73) -> dict:
    return {
        "meta": {
            "benchmark": "CodeReviewer-MSG",
            "generated_at": "2026-12-25T12:05:00+00:00",
            "agents_evaluated": ["SecurityAgent"],
            "counts": {"samples_loaded": 200},
        },
        "comment_level": {
            "n_samples": 200,
            "n_reference_comments": 200,
            "n_predicted_findings": findings,
            "n_matched_pairs": 0,
            "n_matched_findings": 0,
            "n_addressable_references": 16,
            "n_addressable_matched_references": 0,
            "n_non_addressable_references": 184,
            "n_unmatched_findings": findings,
            "recall_all_references": 0.0,
            "recall_addressable_references": 0.0,
            "precision_lower_bound": 0.0,
            "overall": {
                "tp": 0,
                "fp": findings,
                "fn": 200,
                "recall": 0.0,
                "precision": 0.0,
                "f1": 0.0,
            },
            "per_category": {
                "complexity": {
                    "references": 10,
                    "matched_references": 0,
                    "findings": 5,
                    "matched_findings": 0,
                    "recall": 0.0,
                    "precision_lower_bound": 0.0,
                }
            },
        },
        "matching_diagnostics": {
            "global": {
                "association_records": 120,
                "candidate_pairs": findings,
                "matched_pairs": 0,
                "rejected_pairs": findings,
            }
        },
        "samples": [{"sample_id": "msg-1", "label": "comment"}],
    }


def _ref_payload(*, mode: str = "deterministic", attempts: int = 200) -> dict:
    if mode == "llm":
        counts = {
            "attempted": attempts,
            "statuses": {"ok": 1, "no_change": 1, "llm_error": 1},
            "syntax_checked": attempts,
            "syntax_valid": attempts,
            "functional_tests_executed": 0,
        }
        metrics = {
            "attempted": attempts,
            "valid_refinements": 1,
            "valid_refinement_rate": 1 / attempts,
            "no_change_rate": 1 / attempts,
            "syntax_valid_rate": 1.0,
            "functional_tests_executed": 0,
        }
        comparison = {
            "comparable": attempts,
            "exact_matches": 0,
            "exact_match_rate": 0.0,
            "mean_line_similarity": 0.8,
            "mean_changed_lines_overlap": 0.0,
        }
    else:
        counts = {
            "attempted": attempts,
            "statuses": {"no_change": attempts},
            "syntax_checked": attempts,
            "syntax_valid": 188,
            "functional_tests_executed": 0,
        }
        metrics = {
            "attempted": attempts,
            "valid_refinements": 0,
            "valid_refinement_rate": 0.0,
            "no_change_rate": 1.0,
            "syntax_valid_rate": 0.94,
            "functional_tests_executed": 0,
        }
        comparison = {
            "comparable": attempts,
            "exact_matches": 0,
            "exact_match_rate": 0.0,
            "mean_line_similarity": 0.9866,
            "mean_changed_lines_overlap": 0.0,
        }
    return {
        "meta": {
            "benchmark": "CodeReviewer-REF",
            "generated_at": "2026-12-24T22:40:00+00:00"
            if mode == "llm"
            else "2026-12-25T12:10:00+00:00",
            "mode": mode,
            "counts": counts,
        },
        "metrics": metrics,
        "reference_comparison": comparison,
        "samples": [{"sample_id": f"ref-{index}"} for index in range(attempts)],
    }


def _static_payload(*, harness_evaluated: bool = True, legacy: bool = True) -> dict:
    harness = {
        "status": "evaluated" if harness_evaluated else "not_evaluated",
        "harness_judged": 4 if harness_evaluated else 0,
        "confirmed_resolutions": 1 if harness_evaluated else 0,
        "note": "journal dans reports/eval/swebench_static/run.log",
    }
    instances = [
        {
            "instance_id": f"inst-{index}",
            "generation_status": "ok" if index < 4 else "empty",
            "patch_generated": index < 4,
            "applies_cleanly": index < 4,
            "syntax_valid": index < 4,
            "harness_validated": index < 4,
            "resolution_status": "resolved_confirmed"
            if index == 0
            else ("not_resolved" if index < 4 else "not_evaluated"),
        }
        for index in range(5)
    ]
    return {
        "meta": {
            "benchmark": "SWE-bench-Static",
            "generated_at": "2026-12-25T12:15:00+00:00",
            "model_name": "PatchGenerator",
            "harness": harness,
            "predictions_path": r"C:\Users\ADMIN\secret\predictions.jsonl",
        },
        "counts": {
            "instances_loaded": 5,
            "patches_generated": 4,
            "patches_empty": 1,
            "patches_applying_cleanly": 4,
            "patches_syntactically_valid": 4,
            "patches_same_files_as_reference": 2,
        },
        "rates": {
            "generation_rate": 0.8,
            "applies_cleanly_rate_among_generated": 1.0,
            "syntax_valid_rate_among_generated": 1.0,
            "same_files_rate_among_generated": 0.5,
        },
        "validation": {
            "counts": {
                "tests_executed": 4 if harness_evaluated else 0,
                "tests_passed": 1 if harness_evaluated else None,
                "tests_failed": 3 if harness_evaluated else None,
                "resolved_confirmed": 1 if harness_evaluated else None,
            },
            "denominators": {"judged_by_harness": 4 if harness_evaluated else 0},
            "rates": {
                "tests_passed_rate_among_judged": 0.25 if harness_evaluated else None,
                "official_resolution_rate_among_submitted": 0.2 if harness_evaluated else None,
            },
        },
        "limitations": ["Limite historique obsolète : toutes les instances restent non résolues."]
        if legacy
        else [],
        "instances": instances,
    }


def _diagnosis_payload() -> dict:
    return {
        "meta": {
            "benchmark": "SWE-bench-Diagnosis",
            "generated_at": "2026-12-25T12:20:00+00:00",
            "config": {"agents": ["SecurityAgent", "TechnicalDebtAgent"]},
            "counts": {"instances_evaluated": 5},
        },
        "metrics": {
            "reverse_flag_rate": 0.0,
            "forward_false_alarm_rate": 0.2,
            "discrimination_youden_j": -0.2,
            "reverse_localization_rate": 0.0,
            "reverse_patch_file_hit_rate": 0.0,
        },
        "confidence_intervals": {
            "reverse_flag_rate": {"low": 0.0, "high": 0.0},
            "forward_false_alarm_rate": {"low": 0.02, "high": 0.52},
        },
        "instances": [
            {
                "instance_id": f"diag-{index}",
                "scenarios": {
                    "reverse": {
                        "flagged": False,
                        "localized": False,
                        "touches_patch_file": False,
                    },
                    "forward": {"flagged": index == 0},
                },
            }
            for index in range(5)
        ],
    }


def _resolution_payload() -> dict:
    return {
        "meta": {
            "benchmark": "SWE-bench-Resolution",
            "generated_at": "2026-12-25T12:25:00+00:00",
            "model_name": "PatchGenerator",
        },
        "generation": {
            "n_instances": 5,
            "status_counts": {"ok": 4, "llm_error": 1},
            "valid_patch_rate": 0.8,
            "details": [{"instance_id": f"res-{index}"} for index in range(5)],
        },
        "resolution": {"status": "not_evaluated", "reason": "harness_not_requested"},
        "limitations": ["La résolution n'a pas été demandée."],
        "samples": [{"instance_id": f"res-{index}"} for index in range(5)],
    }


def test_status_taxonomy_metric_shape_real_zero_and_zero_denominator():
    assert tuple(STATUS_TAXONOMY) == (
        "measured_zero",
        "measured",
        "not_applicable",
        "insufficient_data",
        "not_evaluated",
        "in_progress",
        "failed",
        "available",
    )
    payload = _cls_payload(
        tp=0,
        fp=0,
        fn=1,
        tn=1,
        n_samples=2,
        values={
            "accuracy": 0.5,
            "precision": None,
            "recall": 0.0,
            "f1": None,
            "mcc": None,
            "balanced_accuracy": None,
            "prevalence": 0.5,
            "flag_rate": 0.0,
        },
    )
    presentation = _present("cls", "codereviewer_cls_zero", payload)
    metrics = {metric["id"]: metric for metric in presentation["metrics"]}

    required = {
        "id",
        "label_key",
        "doc_id",
        "definition_key",
        "interpretation_key",
        "interpretation_low_key",
        "limits_key",
        "value",
        "format",
        "unit",
        "numerator",
        "denominator",
        "status",
        "reason_key",
        "formula_key",
        "lower_bound",
        "caveat_key",
    }
    for metric in metrics.values():
        assert required <= set(metric)
        assert metric["doc_id"]
        assert metric["definition_key"].startswith("evaluation.metricDocs.")
        assert metric["interpretation_key"].endswith(".high")
        assert metric["interpretation_low_key"].endswith(".low")
        assert metric["limits_key"].endswith(".limits")

    assert metrics["accuracy"]["formula_key"] == "evaluation.metrics.accuracy.formula"
    assert metrics["accuracy"]["definition_key"] == "evaluation.metricDocs.accuracy.definition"
    assert metrics["precision"]["value"] is None
    assert metrics["precision"]["denominator"] == 0
    assert metrics["precision"]["status"] == "not_applicable"
    assert metrics["precision"]["reason_key"] == "evaluation.reasons.zero_denominator"
    assert metrics["mcc"]["status"] == "not_applicable"
    assert metrics["mcc"]["reason_key"] == "evaluation.reasons.zero_denominator"
    assert metrics["recall"]["value"] == 0
    assert metrics["recall"]["status"] == "measured_zero"
    assert metrics["recall"]["numerator"] == 0
    assert metrics["recall"]["denominator"] == 1
    assert metrics["flag_rate"]["status"] == "measured_zero"
    assert metrics["flag_rate"]["numerator"] == 0
    assert metrics["flag_rate"]["denominator"] == 2
    assert metrics["accuracy"]["status"] == "measured"
    assert metrics["balanced_accuracy"]["value"] is None
    assert metrics["balanced_accuracy"]["status"] == "not_evaluated"
    assert metrics["balanced_accuracy"]["reason_key"] == "evaluation.reasons.not_persisted"
    for name in ("macro_f1", "micro_f1", "weighted_f1"):
        assert metrics[name]["value"] is None
        assert metrics[name]["status"] == "not_applicable"
        assert metrics[name]["reason_key"] == "evaluation.reasons.binary_only"
    assert presentation["report"]["performance_status"] == "not_assessed_by_threshold"

    explicit = make_metric("custom_metric", None, status="insufficient_data")
    assert explicit["status"] == "insufficient_data"
    assert make_metric("custom_zero", 0, status="measured")["status"] == "measured_zero"


def test_cls_presentation_confusion_metrics_charts_and_analysis():
    presentation = _present("cls", "codereviewer_cls_200", _cls_payload())
    metrics = {metric["id"]: metric for metric in presentation["metrics"]}

    assert presentation["category"]["id"] == "cls"
    assert presentation["category"]["scope"] == "official"
    assert presentation["report"]["sample_count"] == 200
    assert presentation["report"]["evaluation_status"] == "completed"
    assert presentation["report"]["execution_status"] == "succeeded"
    assert presentation["report"]["protocol_status"] == "complete"
    assert presentation["report"]["performance_status"] == "not_assessed_by_threshold"

    assert (
        metrics["tp"]["value"],
        metrics["fp"]["value"],
        metrics["fn"]["value"],
        metrics["tn"]["value"],
    ) == (16, 20, 88, 76)
    assert metrics["accuracy"]["numerator"] == 92
    assert metrics["accuracy"]["denominator"] == 200
    assert metrics["precision"]["numerator"] == 16
    assert metrics["precision"]["denominator"] == 36
    assert metrics["recall"]["numerator"] == 16
    assert metrics["recall"]["denominator"] == 104
    assert metrics["f1"]["numerator"] == 32
    assert metrics["f1"]["denominator"] == 140
    assert metrics["mcc"]["numerator"] == 16 * 76 - 20 * 88
    assert math.isclose(
        metrics["mcc"]["denominator"], math.sqrt((16 + 20) * (16 + 88) * (76 + 20) * (76 + 88))
    )
    assert metrics["prevalence"]["numerator"] == 104
    assert metrics["prevalence"]["denominator"] == 200
    assert metrics["flag_rate"]["numerator"] == 36
    assert metrics["flag_rate"]["denominator"] == 200
    assert metrics["accuracy"]["confidence_interval"] == {"low": 0.39, "high": 0.53}
    assert metrics["balanced_accuracy"]["status"] == "not_evaluated"
    for name in ("macro_f1", "micro_f1", "weighted_f1"):
        assert metrics[name]["status"] == "not_applicable"
        assert metrics[name]["reason_key"] == "evaluation.reasons.binary_only"

    charts = {chart["id"]: chart for chart in presentation["charts"]}
    assert set(charts) == {"cls_confusion_matrix", "cls_metric_bars", "cls_prediction_distribution"}
    confusion = charts["cls_confusion_matrix"]
    assert confusion["type"] == "confusion_matrix"
    assert confusion["x_label_key"] == "evaluation.charts.actual_class"
    assert confusion["y_label_key"] == "evaluation.charts.predicted_class"
    assert confusion["legend_key"] == "evaluation.charts.cls_confusion_legend"
    assert confusion["explanation_key"] == "evaluation.charts.cls_confusion_explanation"
    assert confusion["interpretation_key"] == "evaluation.charts.cls_confusion_interpretation"
    cells = [cell for row in confusion["rows"] for cell in row["cells"]]
    assert {cell["id"]: cell["value"] for cell in cells} == {"tp": 16, "fp": 20, "fn": 88, "tn": 76}

    analysis = presentation["analysis"]
    assert analysis["summary"]["code"] == "evaluation.interpretations.cls_summary"
    assert analysis["strengths"]
    assert analysis["improvements"]
    assert analysis["anomalies"]
    assert analysis["confidence"]["level"] in {"low", "medium", "high"}
    assert presentation["samples"]["total"] == 2

    card_only = _present("cls", "codereviewer_cls_200", _cls_payload(), with_view=False)
    assert card_only["charts"] == []
    assert card_only["samples"] is None


def test_msg_presentation_lower_bounds_unmatched_warning_and_no_invented_category_f1():
    presentation = _present("msg", "codereviewer_msg_200", _msg_payload())
    metrics = {metric["id"]: metric for metric in presentation["metrics"]}
    assert metrics["reference_comments"]["value"] == 200
    assert metrics["predicted_findings"]["value"] == 73
    assert metrics["matched_pairs"]["value"] == 0
    assert metrics["matched_pairs"]["status"] == "measured_zero"
    assert metrics["addressable_references"]["value"] == 16
    assert metrics["non_addressable_references"]["value"] == 184
    assert metrics["unmatched_findings"]["value"] == 73
    assert metrics["unmatched_findings"]["lower_bound"] is True
    assert (
        metrics["unmatched_findings"]["caveat_key"]
        == "evaluation.reasons.unmatched_not_false_positive"
    )
    assert metrics["recall_all"]["status"] == "measured_zero"
    assert metrics["recall_all"]["numerator"] == 0
    assert metrics["recall_all"]["denominator"] == 200
    assert metrics["recall_addressable"]["numerator"] == 0
    assert metrics["recall_addressable"]["denominator"] == 16
    assert metrics["precision_lower_bound"]["value"] == 0
    assert metrics["precision_lower_bound"]["lower_bound"] is True
    assert metrics["precision_lower_bound"]["numerator"] == 0
    assert metrics["precision_lower_bound"]["denominator"] == 73
    assert metrics["f1_global"]["lower_bound"] is True
    assert metrics["f1_global"]["status"] == "measured_zero"
    assert not any("f1" in metric_id and metric_id != "f1_global" for metric_id in metrics)

    charts = {chart["id"]: chart for chart in presentation["charts"]}
    assert {"msg_counts", "msg_rates", "msg_categories", "msg_matching"} <= set(charts)
    category_chart = charts["msg_categories"]
    assert category_chart["type"] == "table"
    assert category_chart["x_label_key"] == "evaluation.charts.category"
    assert category_chart["y_label_key"] == "evaluation.charts.metric"
    column_ids = [column["id"] for column in category_chart["columns"]]
    assert "f1" not in column_ids
    assert "category" in column_ids
    assert category_chart["rows"][0]["category"] == "complexity"
    assert category_chart["rows"][0]["recall"] == 0.0

    analysis = presentation["analysis"]
    assert "evaluation.interpretations.msg_unmatched_findings_warning" in _codes(
        analysis["improvements"]
    )
    assert "evaluation.interpretations.msg_lower_bound_not_exact" in _codes(analysis["anomalies"])
    assert "evaluation.interpretations.msg_zero_matches_warning" in _codes(analysis["anomalies"])
    limits = _codes(analysis["limits"])
    assert "evaluation.limits.msg_partial_truth" in limits
    assert "evaluation.limits.msg_lower_bound" in limits
    assert "evaluation.limits.msg_lexical_matching" in limits


def test_ref_presentation_syntax_warning_functional_not_evaluated_and_llm_small_sample():
    presentation = _present("ref", "codereviewer_ref_200", _ref_payload())
    metrics = {metric["id"]: metric for metric in presentation["metrics"]}
    assert metrics["attempts"]["value"] == 200
    assert metrics["no_change_count"]["value"] == 200
    assert metrics["valid_refinements"]["value"] == 0
    assert metrics["valid_refinements"]["status"] == "measured_zero"
    assert metrics["valid_refinement_rate"]["status"] == "measured_zero"
    assert metrics["valid_refinement_rate"]["numerator"] == 0
    assert metrics["valid_refinement_rate"]["denominator"] == 200
    assert metrics["no_change_rate"]["value"] == 1.0
    assert metrics["syntax_checked_count"]["value"] == 200
    assert metrics["syntax_valid_count"]["value"] == 188
    assert metrics["syntax_valid_rate"]["value"] == 0.94
    assert metrics["syntax_valid_rate"]["numerator"] == 188
    assert metrics["syntax_valid_rate"]["denominator"] == 200
    assert metrics["syntax_valid_rate"]["caveat_key"] == "evaluation.reasons.ref_syntax_unchanged"
    assert metrics["functional_tests_executed"]["value"] == 0
    assert metrics["functional_tests_executed"]["status"] == "measured_zero"
    assert metrics["functional_validation"]["value"] is None
    assert metrics["functional_validation"]["status"] == "not_evaluated"
    assert (
        metrics["functional_validation"]["reason_key"] == "evaluation.reasons.no_functional_tests"
    )
    assert metrics["reference_acceptance"]["status"] == "not_evaluated"
    assert metrics["reference_acceptance"]["reason_key"] == "evaluation.reasons.not_in_protocol"
    assert metrics["reference_exact_match_rate"]["status"] == "measured_zero"
    assert metrics["reference_line_similarity"]["value"] == 0.9866
    assert metrics["reference_line_similarity"]["denominator"] == 200
    assert metrics["reference_changed_overlap"]["status"] == "measured_zero"

    analysis = presentation["analysis"]
    improvement_codes = _codes(analysis["improvements"])
    assert "evaluation.interpretations.ref_all_no_change" in improvement_codes
    assert "evaluation.interpretations.ref_no_functional" in improvement_codes
    assert "evaluation.interpretations.ref_reference_acceptance_unavailable" in improvement_codes
    anomaly_codes = _codes(analysis["anomalies"])
    assert "evaluation.interpretations.ref_syntax_unchanged_warning" in anomaly_codes
    assert "evaluation.interpretations.ref_similarity_inflated" in anomaly_codes
    charts = {chart["id"]: chart for chart in presentation["charts"]}
    assert (
        charts["ref_reference_comparison"]["interpretation_key"]
        == "evaluation.charts.ref_reference_unchanged_interpretation"
    )

    llm = _present("ref", "codereviewer_ref_llm", _ref_payload(mode="llm", attempts=3))
    llm_metrics = {metric["id"]: metric for metric in llm["metrics"]}
    assert llm_metrics["valid_refinements"]["value"] == 1
    assert llm["analysis"]["confidence"]["level"] == "low"
    assert "evaluation.interpretations.ref_llm_small_sample" in _codes(llm["analysis"]["anomalies"])
    assert "evaluation.interpretations.ref_llm_small_sample" in _codes(llm["analysis"]["limits"])


def test_swebench_static_separates_pipeline_stages_and_corrects_stale_limitation():
    presentation = _present("swebench", "swebench_static", _static_payload())
    metrics = {metric["id"]: metric for metric in presentation["metrics"]}
    assert metrics["instances_loaded"]["value"] == 5
    assert metrics["patches_generated"]["value"] == 4
    assert metrics["patches_generated"]["numerator"] == 4
    assert metrics["patches_generated"]["denominator"] == 5
    assert metrics["generation_rate"]["value"] == 0.8
    assert metrics["patches_empty"]["value"] == 1
    assert metrics["patches_applying_cleanly"]["value"] == 4
    assert metrics["patches_applying_cleanly"]["numerator"] == 4
    assert metrics["patches_applying_cleanly"]["denominator"] == 4
    assert metrics["application_rate_among_generated"]["value"] == 1.0
    assert metrics["patches_syntactically_valid"]["value"] == 4
    assert metrics["syntax_valid_rate_among_generated"]["value"] == 1.0
    assert metrics["patches_same_files_as_reference"]["value"] == 2
    assert metrics["same_files_rate_among_generated"]["value"] == 0.5
    assert metrics["harness_judged"]["value"] == 4
    assert metrics["tests_passed"]["value"] == 1
    assert metrics["tests_passed_rate_among_judged"]["value"] == 0.25
    assert metrics["tests_passed_rate_among_judged"]["numerator"] == 1
    assert metrics["tests_passed_rate_among_judged"]["denominator"] == 4
    assert metrics["confirmed_resolutions"]["value"] == 1
    assert metrics["confirmed_resolution_rate"]["value"] == 0.2
    assert metrics["confirmed_resolution_rate"]["numerator"] == 1
    assert metrics["confirmed_resolution_rate"]["denominator"] == 5
    assert metrics["confirmed_resolution_rate"]["status"] == "measured"
    assert presentation["report"]["protocol_status"] == "complete"
    assert presentation["report"]["execution_status"] == "succeeded"

    charts = {chart["id"]: chart for chart in presentation["charts"]}
    pipeline = charts["swebench_pipeline"]
    assert pipeline["type"] == "pipeline"
    assert [step["id"] for step in pipeline["steps"]] == [
        "instances_loaded",
        "patches_generated",
        "patches_empty",
        "patches_applying_cleanly",
        "patches_syntactically_valid",
        "patches_same_files_as_reference",
        "harness_judged",
        "tests_passed",
        "confirmed_resolutions",
    ]
    grid = charts["swebench_instance_status"]
    assert grid["type"] == "status_grid"
    assert [column["id"] for column in grid["columns"]] == [
        "generation",
        "application",
        "syntax",
        "harness",
        "resolution",
    ]
    assert grid["rows"][0]["cells"][4]["value"] == "resolved_confirmed"
    assert grid["rows"][4]["cells"][4]["value"] == "not_evaluated"

    anomalies = presentation["analysis"]["anomalies"]
    corrected = [
        item
        for item in anomalies
        if item["code"] == "evaluation.interpretations.static_legacy_limitation_corrected"
    ]
    assert corrected
    assert corrected[0]["params"] == {"judged": 4, "resolved": 1}

    not_evaluated = _present(
        "swebench", "swebench_static_no_harness", _static_payload(harness_evaluated=False)
    )
    ne_metrics = {metric["id"]: metric for metric in not_evaluated["metrics"]}
    for name in (
        "harness_judged",
        "tests_passed",
        "tests_passed_rate_among_judged",
        "confirmed_resolutions",
        "confirmed_resolution_rate",
    ):
        assert ne_metrics[name]["value"] is None
        assert ne_metrics[name]["status"] == "not_evaluated"
        assert ne_metrics[name]["reason_key"] == "evaluation.reasons.harness_not_evaluated"
    assert not_evaluated["report"]["protocol_status"] == "partial_protocol"
    assert not_evaluated["report"]["execution_status"] == "succeeded"
    assert not_evaluated["analysis"]["anomalies"] == []


def test_swebench_diagnosis_derives_specificity_and_never_invents_precision():
    presentation = _present("swebench", "swebench_diagnosis", _diagnosis_payload())
    metrics = {metric["id"]: metric for metric in presentation["metrics"]}
    assert metrics["instances_evaluated"]["value"] == 5
    assert metrics["regression_rate"]["value"] == 0.0
    assert metrics["regression_rate"]["status"] == "measured_zero"
    assert metrics["regression_rate"]["numerator"] == 0
    assert metrics["regression_rate"]["denominator"] == 5
    assert metrics["false_positive_rate"]["value"] == 0.2
    assert metrics["false_positive_rate"]["numerator"] == 1
    assert metrics["false_positive_rate"]["denominator"] == 5
    assert metrics["specificity"]["value"] == 0.8
    assert metrics["specificity"]["numerator"] == 4
    assert metrics["specificity"]["denominator"] == 5
    assert metrics["specificity"]["status"] == "measured"
    assert metrics["specificity"]["reason_key"] == "evaluation.reasons.derived_from_persisted"
    assert metrics["youden_j"]["value"] == -0.2
    assert metrics["youden_j"]["numerator"] == -0.2
    assert metrics["youden_j"]["denominator"] == 1
    assert metrics["reverse_localization_rate"]["status"] == "measured_zero"
    assert metrics["reverse_localization_rate"]["denominator"] == 5
    assert metrics["reverse_localization_rate"]["doc_id"] == "reverse_localization_rate"
    assert metrics["reverse_patch_file_hit_rate"]["status"] == "measured_zero"
    assert metrics["reverse_patch_file_hit_rate"]["doc_id"] == "reverse_patch_file_hit_rate"
    assert not any("precision" in metric_id for metric_id in metrics)

    charts = {chart["id"]: chart for chart in presentation["charts"]}
    assert set(charts) == {"diagnosis_rates", "diagnosis_youden", "diagnosis_scenarios"}
    youden = charts["diagnosis_youden"]
    assert youden["type"] == "signed_bar"
    assert (youden["min"], youden["max"], youden["zero"]) == (-1, 1, 0)
    assert youden["interpretation_key"] == "evaluation.charts.diagnosis_youden_negative"
    assert not any(chart["id"].endswith("confusion_matrix") for chart in presentation["charts"])

    analysis = presentation["analysis"]
    assert "evaluation.interpretations.diagnosis_zero_sensitivity" in _codes(
        analysis["improvements"]
    )
    assert "evaluation.interpretations.diagnosis_false_alarms" in _codes(analysis["improvements"])
    assert "evaluation.interpretations.diagnosis_insufficient_discrimination" in _codes(
        analysis["improvements"]
    )
    assert "evaluation.interpretations.diagnosis_no_localization" in _codes(
        analysis["improvements"]
    )
    assert "evaluation.interpretations.diagnosis_negative_youden" in _codes(analysis["anomalies"])
    assert "evaluation.interpretations.diagnosis_not_resolution" in _codes(analysis["anomalies"])
    assert "evaluation.interpretations.diagnosis_precision_not_available" in _codes(
        analysis["limits"]
    )


def test_swebench_resolution_keeps_generation_separate_from_resolution():
    presentation = _present("swebench", "swebench_resolution", _resolution_payload())
    metrics = {metric["id"]: metric for metric in presentation["metrics"]}
    assert presentation["category"]["id"] == "swebench_resolution"
    assert presentation["report"]["protocol_status"] == "partial_protocol"
    assert presentation["report"]["execution_status"] == "partial"
    assert metrics["resolution_instances"]["value"] == 5
    assert metrics["generation_success_count"]["value"] == 4
    assert metrics["generation_success_count"]["numerator"] == 4
    assert metrics["generation_success_count"]["denominator"] == 5
    assert metrics["generation_error_count"]["value"] == 1
    assert metrics["valid_patch_rate"]["value"] == 0.8
    assert metrics["valid_patch_rate"]["numerator"] == 4
    assert metrics["valid_patch_rate"]["denominator"] == 5
    assert metrics["application_status"]["value"] is None
    assert metrics["application_status"]["status"] == "not_evaluated"
    assert metrics["application_status"]["reason_key"] == "evaluation.reasons.not_in_report"
    assert metrics["harness_evaluation"]["value"] is None
    assert metrics["harness_evaluation"]["status"] == "not_evaluated"
    assert metrics["harness_evaluation"]["reason_key"] == "evaluation.reasons.harness_not_requested"
    assert metrics["confirmed_resolution_status"]["value"] is None
    assert metrics["confirmed_resolution_status"]["status"] == "not_evaluated"
    assert (
        metrics["confirmed_resolution_status"]["reason_key"]
        == "evaluation.reasons.harness_not_requested"
    )
    assert "confirmed_resolution_rate" not in metrics

    charts = {chart["id"]: chart for chart in presentation["charts"]}
    assert set(charts) == {"resolution_generation_status", "resolution_stages"}
    stages = charts["resolution_stages"]
    assert stages["type"] == "pipeline"
    step_map = {step["id"]: step for step in stages["steps"]}
    assert step_map["generation_success_count"]["count"] == 4
    assert step_map["valid_patch_rate"]["status"] == "measured"
    assert step_map["application_status"]["status"] == "not_evaluated"
    assert step_map["harness_evaluation"]["status"] == "not_evaluated"
    assert step_map["confirmed_resolution_status"]["status"] == "not_evaluated"
    assert not any("static" in chart["id"] for chart in presentation["charts"])

    analysis = presentation["analysis"]
    assert (
        analysis["summary"]["code"] == "evaluation.interpretations.resolution_summary_not_evaluated"
    )
    assert "evaluation.interpretations.resolution_valid_not_resolved" in _codes(
        analysis["improvements"]
    )
    assert "evaluation.interpretations.resolution_harness_not_requested" in _codes(
        analysis["improvements"]
    )
    assert "evaluation.interpretations.resolution_no_static_comparison" in _codes(
        analysis["anomalies"]
    )
    assert "evaluation.limits.resolution_valid_not_resolved" in _codes(analysis["limits"])


def test_all_six_categories_expose_chart_axes_legend_explanation_and_interpretation():
    presentations = {
        "ref": _present("ref", "codereviewer_ref_200", _ref_payload()),
        "msg": _present("msg", "codereviewer_msg_200", _msg_payload()),
        "cls": _present("cls", "codereviewer_cls_200", _cls_payload()),
        "swebench_static": _present("swebench", "swebench_static", _static_payload()),
        "swebench_diagnosis": _present("swebench", "swebench_diagnosis", _diagnosis_payload()),
        "swebench_resolution": _present("swebench", "swebench_resolution", _resolution_payload()),
    }
    assert list(presentations) == list(CATEGORY_ORDER)
    for category, presentation in presentations.items():
        assert presentation["category"]["id"] == category
        assert presentation["charts"], category
        for chart in presentation["charts"]:
            for key in (
                "title_key",
                "x_label_key",
                "y_label_key",
                "legend_key",
                "explanation_key",
                "interpretation_key",
                "status",
            ):
                assert chart.get(key), f"{category}:{chart.get('id')} missing {key}"
            assert chart["status"] in STATUS_TAXONOMY


def test_comparison_compatible_incompatible_gaps_warnings_and_zero_reference(tmp_path):
    left_payload = _cls_payload(
        tp=2,
        fp=1,
        fn=2,
        tn=1,
        n_samples=5,
        values={
            "accuracy": 0.6,
            "precision": 0.6667,
            "recall": 0.5,
            "f1": 0.5714,
            "balanced_accuracy": 0.6,
            "prevalence": 0.8,
            "flag_rate": 0.6,
        },
    )
    right_payload = _cls_payload()
    left = build_task_view(
        _write_root(tmp_path / "left", left_payload, "codereviewer_cls_5-u1_abcdef"),
        "cls",
        "codereviewer_cls_5-u1_abcdef",
    )
    right = build_task_view(
        _write_root(tmp_path / "right", right_payload, "codereviewer_cls_200"),
        "cls",
        "codereviewer_cls_200",
    )
    result = compare_views(left, right)
    assert result["compatible"] is True
    assert result["reasons"] == []
    warning_codes = _codes(result["warnings"])
    assert "evaluation.interpretations.compare_sample_size_warning" in warning_codes
    assert "evaluation.interpretations.compare_small_sample_warning" in warning_codes
    rows = {row["id"]: row for row in result["rows"]}
    accuracy = rows["accuracy"]
    assert accuracy["left"]["value"] == 0.6
    assert accuracy["right"]["value"] == 0.46
    assert math.isclose(accuracy["absolute_gap"], -0.14)
    assert math.isclose(accuracy["relative_gap"], -0.14 / 0.6)
    assert accuracy["note_key"] is None
    assert rows["macro_f1"]["left"]["value"] is None
    assert rows["macro_f1"]["note_key"] == "evaluation.reasons.value_not_numeric"
    assert rows["balanced_accuracy"]["right"]["value"] is None
    assert rows["balanced_accuracy"]["note_key"] == "evaluation.reasons.value_not_numeric"

    zero_left = make_metric(
        "accuracy", 0.0, fmt="percent", numerator=0, denominator=10, doc_id="accuracy"
    )
    zero_right = make_metric(
        "accuracy", 0.5, fmt="percent", numerator=5, denominator=10, doc_id="accuracy"
    )
    zero_result = compare_views(
        _fake_view("a", "cls", "protocol", [zero_left], 10),
        _fake_view("b", "cls", "protocol", [zero_right], 10),
    )
    assert zero_result["compatible"] is True
    zero_row = zero_result["rows"][0]
    assert zero_row["absolute_gap"] == 0.5
    assert zero_row["relative_gap"] is None
    assert zero_row["note_key"] == "evaluation.reasons.relative_zero_reference"

    incompatible = compare_views(
        left, _present_as_view(tmp_path / "msg", "msg", "codereviewer_msg_200", _msg_payload())
    )
    assert incompatible["compatible"] is False
    assert incompatible["rows"] == []
    reason_codes = _codes(incompatible["reasons"])
    assert "evaluation.interpretations.compare_different_category" in reason_codes
    assert "evaluation.interpretations.compare_different_protocol" in reason_codes

    different_protocol = compare_views(
        _fake_view("a", "cls", "protocol-a", [zero_left], 10),
        _fake_view("b", "cls", "protocol-b", [zero_right], 10),
    )
    assert "evaluation.interpretations.compare_different_protocol" in _codes(
        different_protocol["reasons"]
    )

    altered_metric = dict(zero_right)
    altered_metric["formula_key"] = "evaluation.metrics.other.formula"
    different_definition = compare_views(
        _fake_view("a", "cls", "protocol", [zero_left], 10),
        _fake_view("b", "cls", "protocol", [altered_metric], 10),
    )
    assert "evaluation.interpretations.compare_different_definitions" in _codes(
        different_definition["reasons"]
    )

    unreadable = compare_views({"status": "error", "report_id": "a"}, left)
    assert unreadable["compatible"] is False
    assert "evaluation.interpretations.compare_not_readable" in _codes(unreadable["reasons"])


def _write_root(parent, payload: dict, report_id: str):
    import json
    from pathlib import Path

    root = Path(parent)
    target = root / report_id
    target.mkdir(parents=True, exist_ok=True)
    (target / "results.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return root


def _present_as_view(parent, task: str, report_id: str, payload: dict) -> dict:
    root = _write_root(parent, payload, report_id)
    return build_task_view(root, task, report_id)


def _fake_view(
    report_id: str, category: str, protocol: str, metrics: list[dict], samples: int
) -> dict:
    return {
        "status": "ok",
        "report_id": report_id,
        "presentation": {
            "category": {
                "id": category,
                "protocol_key": protocol,
                "scope": "official",
                "dataset": "dataset",
            },
            "report": {
                "generated_at": "2026-12-25T12:00:00+00:00",
                "sample_count": samples,
            },
            "metrics": metrics,
        },
    }
