"""Tests des pages Flask de benchmarks : lecture seule des résultats persistés."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from src.ui import create_app
from src.ui.benchmarks import (
    BenchmarkAccessError,
    build_agents_view,
    build_synthesis_view,
    resolve_report_path,
)

from tests.ui.auth_test_support import register_user


def _settings(tmp_path: Path):
    return SimpleNamespace(reports_dir=str(tmp_path / "reports"))


def _client(tmp_path: Path, *, claim_job_ids: tuple[str, ...] = ()):
    app = create_app(settings=_settings(tmp_path), runner=lambda **_kwargs: {})
    client, user, _ = register_user(app)
    for job_id in claim_job_ids:
        app.extensions["auth_service"].claim_review(job_id, user["id"])
    return client


def _write(tmp_path: Path, report_id: str, payload: dict) -> Path:
    folder = tmp_path / "reports" / "eval" / report_id
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / "results.json"
    target.write_text(
        json.dumps(payload, ensure_ascii=False), encoding="utf-8", errors="strict"
    )
    return target


def _cls_payload(**metrics_override) -> dict:
    metrics = {
        "n_samples": 4,
        "confusion": {"tp": 1, "fp": 1, "fn": 1, "tn": 1},
        "accuracy": 0.9876,
        "precision": 0.5,
        "recall": 0.5,
        "f1": 0.4321,
        "mcc": None,
        "balanced_accuracy": 0.5,
        "prevalence": 0.5,
        "flag_rate": 0.5,
        "per_class": {
            "positive": {
                "support": 2,
                "precision": 0.5,
                "recall": 0.5,
                "f1": 0.5,
                "tp": 1,
                "fn": 1,
            },
            "negative": {
                "support": 2,
                "precision": 0.5,
                "recall": 0.5,
                "f1": 0.5,
                "tn": 1,
                "fp": 1,
            },
        },
    }
    metrics.update(metrics_override)
    payload = {
        "meta": {
            "benchmark": "CodeReviewer-CLS",
            "generated_at": "2026-12-25T03:15:00+00:00",
            "seed": 0,
            "flag_min_severity": "MEDIUM",
            "counts": {
                "samples_loaded": 5,
                "samples_evaluated": 4,
                "samples_excluded": {"unsupported_language:rust": 1},
                "excluded_for_agent_errors": 0,
                "missing_label": 0,
                "total_not_evaluated": 1,
            },
            "definitions": {
                "positive_class": "commentaire de revue humain (y=1 / msg non vide)"
            },
            "confidence_intervals_meta": {
                "method": "percentile",
                "unit": "hunk",
                "n_resamples": 300,
                "confidence_level": 0.95,
                "seed": 0,
            },
        },
        "metrics": metrics,
        "confidence_intervals": {"f1": {"low": 0.1, "high": 0.8}},
        "baselines": {
            "always_positive": {
                "prediction": "always_positive",
                "precision": 0.5,
                "recall": 1.0,
                "f1": 0.6667,
                "accuracy": 0.5,
            }
        },
        "subgroups": {
            "language": {
                "definition": "langage déclaré",
                "groups": {
                    "py": {
                        "n_samples": 4,
                        "accuracy": 0.9876,
                        "precision": 0.5,
                        "recall": 0.5,
                        "f1": 0.4321,
                        "sufficient_data": False,
                    }
                },
            }
        },
        "ablations": {
            "executed": True,
            "method": "workflow relancé sans agent",
            "conditions": {"llm_calls": 0, "budget_difference": "aucun budget LLM"},
            "results": {
                "technical_debt": {
                    "executed": True,
                    "active_agents": ["security"],
                    "elapsed_seconds": 2.5,
                    "execution_conditions": {"llm_calls": 0},
                    "confusion": {"tp": 0, "fp": 0, "fn": 2, "tn": 2},
                    "metrics": {"precision": None, "recall": 0.0, "f1": None},
                }
            },
        },
        "plain_language": {
            "result": "F1 = 0.4321",
            "meaning": "Classe positive = commentaire humain",
            "population_evaluated": 4,
            "cases_excluded": 1,
            "interpretation": "Lecture guidée.",
            "limitation": "Petit échantillon.",
            "examples": "Voir les lignes ci-dessous.",
        },
        "limitations": ["La classe positive n'est pas un bug."],
        "samples": [
            {
                "sample_id": "s-0",
                "evaluated": True,
                "label": True,
                "flagged": True,
                "n_findings": 2,
                "max_severity": "HIGH",
                "language": "py",
                "project": "demo",
                "approximate_reconstruction": False,
            },
            {
                "sample_id": "s-1",
                "evaluated": True,
                "label": False,
                "flagged": False,
                "n_findings": 0,
                "max_severity": None,
                "language": "py",
                "project": "demo",
                "approximate_reconstruction": True,
            },
        ],
    }
    return payload


def test_cls_page_reads_persisted_values_and_links_to_instance(tmp_path):
    _write(tmp_path, "codereviewer_cls", _cls_payload())
    client = _client(tmp_path)
    response = client.get("/benchmarks/cls/codereviewer_cls")
    assert response.status_code == 200
    body = response.get_data(as_text=True)
    # Valeurs persistées telles quelles : 0.4321 ne correspond pas à la confusion (TP=1,FP=1).
    assert "0.4321" in body and "0.9876" in body
    assert "F1 persisté" in body
    assert "commentaire de revue humain" in body
    assert "unsupported_language:rust=1" in body
    assert "Nombre d'enregistrements" in body and "Données utilisées" in body
    assert "Interprétation courte" in body
    assert "MCC" in body and "dénominateur nul" in body
    assert "workflow relancé sans agent" in body
    assert "technical_debt" in body and "aucun budget LLM" in body
    assert "Lecture guidée" in body and "Classe positive = commentaire humain" in body
    assert "/benchmarks/cls/codereviewer_cls/instance/1" in body

    detail = client.get("/benchmarks/cls/codereviewer_cls/instance/1")
    assert detail.status_code == 200
    detail_body = detail.get_data(as_text=True)
    assert "s-1" in detail_body and "approximate_reconstruction" in detail_body
    first = client.get("/benchmarks/cls/codereviewer_cls/instance/0")
    assert "s-0" in first.get_data(as_text=True)
    assert "HIGH" in first.get_data(as_text=True)


def test_old_schema_cls_is_partial_without_recalculation(tmp_path):
    payload = {
        "meta": {
            "generated_at": "2026-12-25T01:00:00+00:00",
            "counts": {"samples_loaded": 2, "samples_evaluated": 2},
        },
        "metrics": {
            "n_samples": 2,
            "confusion": {"tp": 1, "fp": 0, "fn": 1, "tn": 0},
            "accuracy": 0.5,
            "precision": 1.0,
            "recall": 0.5,
            "f1": 0.6667,
            "mcc": None,
        },
        "baseline_always_flag": {"precision": 0.5, "recall": 1.0, "f1": 0.6667},
        "samples": [{"sample_id": "a", "evaluated": True, "label": True, "flagged": True}],
    }
    _write(tmp_path, "codereviewer_cls_200", payload)
    body = _client(tmp_path).get("/benchmarks/cls/codereviewer_cls_200").get_data(as_text=True)
    assert "0.6667" in body
    assert "ancien schéma" in body
    assert "Métriques par classe" in body and "Sous-groupes" in body
    assert "Ablations non exécutées" in body
    assert "Définitions et conventions" in body and "lecture partielle" in body


def test_zero_denominator_metric_is_hidden_with_explanation(tmp_path):
    payload = _cls_payload(
        precision=None,
        f1=None,
        recall=0.0,
        accuracy=0.5,
        mcc=None,
        confusion={"tp": 0, "fp": 0, "fn": 1, "tn": 1},
        per_class={
            "positive": {"support": 1, "precision": None, "recall": 0.0, "f1": None},
            "negative": {"support": 1, "precision": 0.5, "recall": 1.0, "f1": 0.6667},
        },
    )
    _write(tmp_path, "codereviewer_cls", payload)
    body = _client(tmp_path).get("/benchmarks/cls/codereviewer_cls").get_data(as_text=True)
    assert "dénominateur nul" in body
    assert "Précision" in body and "F1" in body
    # Les lignes de métriques indéfinies ne sont pas rendues avec une valeur nulle.
    assert "<td>Précision</td>" not in body
    assert "<td>F1</td>" not in body
    assert "Indisponible" in body


def test_empty_metrics_show_empty_state_not_zero(tmp_path):
    _write(
        tmp_path,
        "codereviewer_cls",
        {"meta": {"counts": {"samples_loaded": 0, "samples_evaluated": 0}}, "metrics": {}},
    )
    client = _client(tmp_path)
    body = client.get("/benchmarks/cls/codereviewer_cls").get_data(as_text=True)
    assert "Aucun échantillon évalué" in body
    assert "0.0" not in body


def test_reports_route_safety_and_traversal(tmp_path):
    _write(tmp_path, "codereviewer_cls", _cls_payload())
    secret = tmp_path / "secret.json"
    secret.write_text('{"secret": "NE_DOIT_PAS_FUITER"}', encoding="utf-8")
    outside = tmp_path / "reports" / "eval" / "outside.json"
    outside.parent.mkdir(parents=True, exist_ok=True)
    outside.write_text('{"secret": "NE_DOIT_PAS_FUITER"}', encoding="utf-8")

    client = _client(tmp_path)
    assert client.get("/benchmarks/cls/codereviewer_cls").status_code == 200
    for url in (
        "/benchmarks/inconnu",
        "/benchmarks/cls/codereviewer_msg_200",
        "/benchmarks/cls/codereviewer_cls_200",
        "/benchmarks/msg/codereviewer_cls",
        "/benchmarks/cls/codereviewer_cls/instance/99",
        "/benchmarks/cls/codereviewer_cls/instance/-1",
        "/benchmarks/swebench/codereviewer_cls",
        "/benchmarks/cls/..%2F..%2Fsecret",
        "/benchmarks/cls/codereviewer_cls/instance/..%2F..%2Fsecret",
    ):
        response = client.get(url)
        assert response.status_code == 404, url
        assert "NE_DOIT_PAS_FUITER" not in response.get_data(as_text=True)
    root = tmp_path / "reports" / "eval"
    with pytest.raises(BenchmarkAccessError):
        resolve_report_path(root, "cls", "../secret")
    with pytest.raises(BenchmarkAccessError):
        resolve_report_path(root, "cls", "..\\secret")
    with pytest.raises(BenchmarkAccessError):
        resolve_report_path(root, "swebench", "codereviewer_cls")
    with pytest.raises(BenchmarkAccessError):
        resolve_report_path(root, "cls", "codereviewer_msg")
    with pytest.raises(FileNotFoundError):
        resolve_report_path(root, "cls", "codereviewer_cls_absent")


def test_missing_and_corrupt_reports_are_loading_failures(tmp_path):
    client = _client(tmp_path)
    body = client.get("/benchmarks").get_data(as_text=True)
    assert "Aucun résultat d'évaluation persisté" in body
    task_body = client.get("/benchmarks/cls").get_data(as_text=True)
    assert "État vide" in task_body
    assert "chart-status" not in task_body

    corrupt_dir = tmp_path / "reports" / "eval" / "codereviewer_msg"
    corrupt_dir.mkdir(parents=True)
    (corrupt_dir / "results.json").write_text("{pas du json", encoding="utf-8")
    bad = tmp_path / "reports" / "eval" / "codereviewer_cls"
    bad.mkdir(parents=True)
    (bad / "results.json").write_text("[1, 2]", encoding="utf-8")

    synthesis = client.get("/benchmarks").get_data(as_text=True)
    assert "Rapports illisibles" in synthesis
    assert "codereviewer_msg" in synthesis and "codereviewer_cls" in synthesis
    error_page = client.get("/benchmarks/msg/codereviewer_msg").get_data(as_text=True)
    assert "Échec de chargement" in error_page and "illisible" in error_page
    assert "chart-status-ok" not in error_page
    history = client.get("/benchmarks/history").get_data(as_text=True)
    assert "codereviewer_msg" in history and "error" in history


@pytest.fixture()
def msg_payload():
    return {
        "meta": {
            "generated_at": "2026-12-25T04:00:00+00:00",
            "seed": 0,
            "agents_evaluated": ["technical_debt", "security"],
            "thresholds_defined_before_evaluation": True,
            "match_config": {
                "strategy": "one_to_one",
                "min_similarity": 0.15,
                "line_tolerance": 0,
            },
            "matching_strategy": {
                "criteria": [
                    "file",
                    "line_overlap",
                    "category",
                    "semantic_similarity",
                    "technical_relevance",
                    "competent_agent",
                ]
            },
            "counts": {
                "samples_loaded": 3,
                "samples_usable": 3,
                "samples_excluded": {},
                "agent_errors_by_agent": {},
            },
            "confidence_intervals_meta": {"method": "percentile", "n_resamples": 300},
        },
        "comment_level": {
            "n_samples": 3,
            "n_reference_comments": 3,
            "n_predicted_findings": 2,
            "n_matched_pairs": 1,
            "n_addressable_references": 2,
            "n_non_addressable_references": 1,
            "recall_all_references": 0.3333,
            "recall_addressable_references": 0.5,
            "precision_lower_bound": 0.5,
            "overall": {"tp": 1, "fp": 1, "fn": 2},
            "per_category": {
                "complexity": {
                    "references": 2,
                    "matched_references": 1,
                    "findings": 2,
                    "matched_findings": 1,
                    "recall": 0.5,
                    "precision_lower_bound": 0.5,
                }
            },
        },
        "comment_level_by_agent": {
            "technical_debt": {
                "n_findings": 2,
                "n_reference_comments": 3,
                "n_addressable_references": 2,
                "n_non_addressable_references": 1,
                "recall_all_references": 0.3333,
                "recall_addressable_references": 0.5,
                "precision_lower_bound": 0.5,
                "tp": 1,
                "fp": 1,
                "fn": 2,
                "addressable_false_negatives": 1,
                "ambiguous_pairs": 0,
                "non_evaluable_samples_for_agent": 0,
            },
            "security": {
                "n_findings": 0,
                "n_reference_comments": 3,
                "n_addressable_references": 0,
                "n_non_addressable_references": 3,
                "recall_all_references": 0.0,
                "recall_addressable_references": None,
                "precision_lower_bound": None,
                "tp": 0,
                "fp": 0,
                "fn": 3,
                "addressable_false_negatives": 0,
                "ambiguous_pairs": 0,
                "non_evaluable_samples_for_agent": 1,
            },
        },
        "matching_diagnostics": {
            "global": {
                "association_records": 6,
                "candidate_pairs": 2,
                "matched_pairs": 1,
                "rejected_pairs": 3,
                "ambiguous_pairs": 1,
                "reason_counts": {"similarity_too_low": 3},
                "criteria_unsatisfied_counts": {"semantic_similarity": 4},
                "final_decision_counts": {"matched": 1, "rejected": 3, "ambiguous": 2},
            }
        },
        "plain_language": {
            "result": "Rappel global = 33.33%",
            "meaning": "Commentaires humains retrouvés",
            "interpretation": "Description guidée.",
            "limitation": "Similarité lexicale.",
        },
        "limitations": ["La similarité est lexicale."],
        "samples": [
            {
                "sample_id": "m-0",
                "language": "py",
                "project": "demo",
                "references": [{"reference_id": "ref-1", "category": "complexity"}],
                "findings": [{"finding_id": "f-1", "agent": "technical_debt"}],
                "matches": [{"finding_id": "f-1", "reference_id": "ref-1"}],
                "decisions": [
                    {
                        "finding_id": "f-1",
                        "reference_id": "ref-1",
                        "similarity": 0.8,
                        "evidence": ["same file", "overlap line 12"],
                        "satisfied_criteria": ["file", "line_overlap"],
                        "unsatisfied_criteria": [],
                        "final_decision": "matched",
                        "justification": "critères satisfaits",
                    }
                ],
                "decision_summary": {"final_decision_counts": {"matched": 1}},
            }
        ],
    }


def test_msg_diagnostics_per_agent_and_agent_comparison(tmp_path, msg_payload):
    _write(tmp_path, "codereviewer_msg", msg_payload)
    _write(tmp_path, "codereviewer_cls", _cls_payload())
    client = _client(tmp_path)
    body = client.get("/benchmarks/msg/codereviewer_msg").get_data(as_text=True)
    assert "0.3333" in body and "0.5000" in body
    assert "Diagnostic du matching" in body
    assert "criteria" in body and "semantic_similarity" in body
    assert "similarité_too_low" not in body or "similarity_too_low" in body
    assert "Seuils déclarés définis avant l&#39;évaluation" in body or (
        "définis avant" in body
    )
    assert "Statistiques persistées par agent" in body
    assert "technical_debt" in body and "security" in body
    assert "indisponible" in body.lower()
    detail = client.get("/benchmarks/msg/codereviewer_msg/instance/0").get_data(as_text=True)
    assert "ref-1" in detail and "same file" in detail and "matched" in detail
    assert "Justification" in detail or "justification" in detail

    agents = client.get("/benchmarks/agents").get_data(as_text=True)
    assert "technical_debt" in agents and "security" in agents
    assert "0.3333" in agents and "0.5000" in agents and "agent retiré" in agents.lower()
    assert "1" in agents
    view = build_agents_view(tmp_path / "reports" / "eval")
    assert len(view["msg_rows"]) == 2
    assert view["ablation_rows"][0]["agent_retire"] == "technical_debt"


def test_old_msg_schema_is_partial_without_recalculation(tmp_path):
    payload = {
        "meta": {
            "generated_at": "2026-12-24T22:40:45+00:00",
            "agents_evaluated": ["technical_debt"],
            "counts": {"samples_loaded": 2, "samples_usable": 2},
        },
        "comment_level": {
            "n_samples": 2,
            "n_reference_comments": 2,
            "n_predicted_findings": 1,
            "n_matched_pairs": 0,
            "recall_all_references": 0.0,
            "recall_addressable_references": 0.0,
            "precision_lower_bound": 0.0,
            "overall": {"tp": 0, "fp": 1, "fn": 2},
        },
        "comment_level_by_agent": {},
        "samples": [],
    }
    _write(tmp_path, "codereviewer_msg", payload)
    client = _client(tmp_path)
    body = client.get("/benchmarks/msg/codereviewer_msg").get_data(as_text=True)
    assert "Ancien schéma" in body or "ancien schéma" in body
    assert "Statistiques persistées par agent" in body
    assert "aucune valeur" in body or "absentes" in body
    assert "0.0" in body


def test_ref_page_separates_syntax_reference_and_functional_tests(tmp_path):
    payload = {
        "meta": {
            "generated_at": "2026-12-25T00:00:00+00:00",
            "mode": "deterministic",
            "llm_available": False,
            "counts": {
                "samples_loaded": 3,
                "attempted": 3,
                "excluded": {},
                "statuses": {"ok": 1, "no_change": 2},
                "syntax_checked": 3,
                "syntax_valid": 2,
            },
        },
        "metrics": {
            "attempted": 3,
            "valid_refinements": 1,
            "valid_refinement_rate": 0.3333,
            "no_change_rate": 0.6667,
            "syntax_valid_rate": 0.6667,
            "llm_error_rate": 0.0,
            "budget_exhausted_rate": 0.0,
        },
        "reference_comparison": {
            "available": True,
            "samples_with_reference": 3,
            "exact_matches": 1,
            "exact_match_rate": 0.3333,
            "mean_line_similarity": 0.8,
            "note": "Comparaison indicative",
        },
        "evaluation_dimensions": {
            "syntactic_validity": "2/3",
            "reference_similarity": "0.8",
            "functional_tests": "indisponibles",
            "isolation": "génération séparée de l'évaluation",
        },
        "limitations": [
            "Un raffinement valide n'est pas une correction fonctionnelle garantie."
        ],
        "samples": [
            {
                "sample_id": "r-0",
                "status": "ok",
                "valid_refinement": True,
                "syntax_checked": True,
                "final_syntax_valid": True,
                "exact_match": True,
                "line_similarity": 1.0,
                "changed_lines_overlap": 1.0,
            }
        ],
    }
    _write(tmp_path, "codereviewer_ref", payload)
    client = _client(tmp_path)
    body = client.get("/benchmarks/ref/codereviewer_ref").get_data(as_text=True)
    assert "0.3333" in body
    assert "Comparaison indicative" in body
    assert "Dimensions d&#39;évaluation séparées" in body or "Dimensions d'évaluation" in body
    assert "Aucun test fonctionnel exécuté" in body
    assert "correction fonctionnelle" in body and "n&#39;est pas une" in body
    detail = client.get("/benchmarks/ref/codereviewer_ref/instance/0").get_data(as_text=True)
    assert "r-0" in detail and "exact_match" in detail

    old = dict(payload)
    old.pop("evaluation_dimensions")
    _write(tmp_path, "codereviewer_ref_200", old)
    old_body = client.get("/benchmarks/ref/codereviewer_ref_200").get_data(as_text=True)
    assert "ancien schéma" in old_body
    assert "Aucun test fonctionnel exécuté" in old_body


def test_swebench_static_states_official_unavailable_and_rates(tmp_path):
    payload = {
        "meta": {
            "generated_at": "2026-12-25T05:00:00+00:00",
            "dataset": "Parquet local",
            "harness": {
                "status": "not_evaluated",
                "reason": "Docker daemon indisponible pour ce test.",
                "confirmed_resolutions": 0,
            },
        },
        "counts": {
            "instances_loaded": 2,
            "patches_generated": 1,
            "patches_empty": 1,
            "patches_applying_cleanly": 1,
            "patches_syntactically_valid": 1,
            "harness_validated": 0,
            "confirmed_resolutions": 0,
        },
        "rates": {
            "generation_rate": 0.5,
            "applies_cleanly_rate_among_generated": 1.0,
            "syntax_valid_rate_among_generated": None,
        },
        "validation": {
            "counts": {
                "patch_generated": 1,
                "patch_empty": 1,
                "patch_applicable": 1,
                "syntax_valid": 1,
                "tests_executed": 0,
                "resolved_confirmed": 0,
                "validation_unavailable": 2,
            },
            "denominators": {
                "total_instances": 2,
                "generated": 2,
                "judged_by_harness": 0,
            },
            "rates": {
                "generation_rate": 0.5,
                "application_rate_among_generated": 1.0,
                "tests_passed_rate_among_judged": None,
                "official_resolution_rate_among_submitted": 0.0,
            },
            "instances": {
                "i-1": {
                    "states": [
                        "patch_generated",
                        "patch_applicable",
                        "syntax_valid",
                        "validation_unavailable",
                    ],
                    "official_validation": "validation_unavailable",
                    "confirmed_resolution": False,
                    "harness_judged": False,
                },
                "i-2": {
                    "states": ["patch_empty", "validation_unavailable"],
                    "official_validation": "validation_unavailable",
                    "confirmed_resolution": False,
                    "harness_judged": False,
                },
            },
        },
        "instances": [
            {
                "instance_id": "i-1",
                "repo": "demo/proj",
                "generation_status": "ok",
                "patch_generated": True,
                "applies_cleanly": True,
                "syntax_valid": True,
            },
            {
                "instance_id": "i-2",
                "repo": "demo/proj",
                "generation_status": "llm_error",
                "patch_generated": False,
                "applies_cleanly": None,
                "syntax_valid": None,
            },
        ],
    }
    _write(tmp_path, "swebench_static", payload)
    _write(
        tmp_path,
        "swebench_diagnosis",
        {
            "meta": {
                "generated_at": "2026-12-24T22:00:00+00:00",
                "counts": {"instances_evaluated": 2},
            },
            "metrics": {
                "reverse_flag_rate": 0.5,
                "forward_false_alarm_rate": 0.0,
                "discrimination_youden_j": 0.5,
                "baseline_always_flag": {
                    "reverse_flag_rate": 1.0,
                    "forward_false_alarm_rate": 1.0,
                },
            },
            "confidence_intervals": {"reverse_flag_rate": {"low": 0.1, "high": 0.9}},
            "instances": [
                {
                    "instance_id": "i-1",
                    "repo": "demo/proj",
                    "scenarios": {
                        "reverse": {"flagged": True, "n_active_findings": 2},
                        "forward": {"flagged": False, "n_active_findings": 0},
                    },
                }
            ],
        },
    )
    _write(
        tmp_path,
        "swebench_resolution",
        {
            "meta": {"generated_at": "2026-12-24T17:00:00+00:00"},
            "generation": {
                "n_instances": 2,
                "status_counts": {"ok": 1, "llm_error": 1},
                "valid_patch_rate": 0.5,
                "llm_calls": 1,
                "details": [
                    {"instance_id": "i-1", "status": "ok", "patch_lines": 12, "errors": []}
                ],
            },
            "resolution": {"status": "not_evaluated", "reason": "harness non demandé"},
        },
    )
    client = _client(tmp_path)
    body = client.get("/benchmarks/swebench/swebench_static").get_data(as_text=True)
    assert "0.5" in body and "patch_generated" in body and "syntax_valid" in body
    assert "dénominateur nul" in body
    assert "tests_passed_rate_among_judged" in body
    assert "<td>tests_passed_rate_among_judged</td>" not in body
    assert "Jugement du harness officiel" in body
    assert "Docker daemon indisponible pour ce test." in body
    assert "indisponible" in body.lower()
    detail = client.get("/benchmarks/swebench/swebench_static/instance/0").get_data(as_text=True)
    assert "i-1" in detail and "validation_unavailable" in detail
    assert "validation_instances_record" in detail

    diagnosis = client.get("/benchmarks/swebench/swebench_diagnosis").get_data(
        as_text=True
    )
    assert "Détection de régression" in diagnosis and "Youden" in diagnosis
    assert "0.9" in diagnosis
    resolution = client.get("/benchmarks/swebench/swebench_resolution").get_data(
        as_text=True
    )
    assert "Aucune résolution confirmée" in resolution
    assert "harness non demandé" in resolution
    assert "i-1" in resolution


def test_history_and_synthesis_list_reports_and_review_jobs(tmp_path):
    _write(tmp_path, "codereviewer_cls", _cls_payload())
    job_dir = tmp_path / "reports" / "demo_shop_42"
    job_dir.mkdir(parents=True)
    (job_dir / "job.json").write_text(
        json.dumps(
            {
                "id": "job-done",
                "status": "done",
                "created_at": "2026-12-25T06:00:00+00:00",
                "finished_at": "2026-12-25T06:01:00+00:00",
                "pr_url": "https://github.com/demo/shop/pull/42",
                "report_paths": {},
                "degraded_agents": [],
                "llm_calls": 2,
                "slug": "demo_shop_42",
            }
        ),
        encoding="utf-8",
    )
    client = _client(tmp_path, claim_job_ids=("job-done",))
    history = client.get("/benchmarks/history").get_data(as_text=True)
    assert "codereviewer_cls" in history
    assert "job-done" in history and "demo/shop/pull/42" in history
    synthesis = client.get("/benchmarks").get_data(as_text=True)
    assert "codereviewer_cls" in synthesis and "0.4321" in synthesis
    assert "aucun score global mixte" in synthesis.lower()
    view = build_synthesis_view(tmp_path / "reports" / "eval")
    assert view["has_data"] is True
    assert view["cards"][0]["task"] == "cls"


def test_untrusted_content_is_escaped(tmp_path):
    payload = _cls_payload()
    payload["plain_language"]["result"] = "<script>alert(1)</script>"
    payload["meta"]["definitions"]["positive_class"] = "<img src=x onerror=alert(1)>"
    payload["samples"][0]["sample_id"] = "<b>sample</b>"
    _write(tmp_path, "codereviewer_cls", payload)
    client = _client(tmp_path)
    body = client.get("/benchmarks/cls/codereviewer_cls").get_data(as_text=True)
    assert "<script>alert(1)</script>" not in body
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in body
    assert "<img src=x" not in body
    detail = client.get("/benchmarks/cls/codereviewer_cls/instance/0").get_data(as_text=True)
    assert "<b>sample</b>" not in detail
