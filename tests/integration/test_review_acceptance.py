"""Le vérificateur de recette : validé sur de vrais rapports (5 PR) et sur des rapports fabriqués."""

import copy
import json

import pytest
from scripts.make_demo_pr_repo import build_demo_repo
from src.analyzers.security.semgrep_runner import semgrep_available
from src.evaluation.review_acceptance import check_review, exit_code, load_reports
from tests.integration.demo_pr_support import PR_NUMBERS, review

HAS_SEMGREP = semgrep_available()


def statuses(checks):
    return {c.id: c.status for c in checks}


@pytest.mark.skipif(not HAS_SEMGREP, reason="Semgrep non installé")
@pytest.mark.parametrize("number", sorted(PR_NUMBERS))
def test_real_offline_reports_of_each_demo_pr_pass_the_acceptance_check(
    number, tmp_path_factory, monkeypatch
):
    repo = build_demo_repo(tmp_path_factory.mktemp("demo") / "repo")
    out = tmp_path_factory.mktemp(f"out{number}")
    review(repo, number, out, monkeypatch)
    checks = check_review(load_reports(out), mode="offline", demo_pr=number)
    failed = [c for c in checks if c.status == "FAIL"]
    assert not failed, failed
    assert any(c.id.startswith("D-") for c in checks)  # la vérité terrain a bien été comparée


@pytest.mark.skipif(not HAS_SEMGREP, reason="Semgrep non installé")
def test_offline_reports_fail_the_llm_mode_check(tmp_path_factory, monkeypatch):
    repo = build_demo_repo(tmp_path_factory.mktemp("demo") / "repo")
    out = tmp_path_factory.mktemp("out")
    review(repo, 1, out, monkeypatch)
    checks = check_review(load_reports(out), mode="llm", demo_pr=1)
    assert exit_code(checks) == 1
    assert statuses(checks)["C02"] == "FAIL"  # agents dégradés : un vrai LLM n'a pas répondu


def finding(i, status="NEW", severity="HIGH", **extra):
    base = {
        "id": i, "status": status, "severity": severity, "category": "injection",
        "title": f"titre {i}", "file": "a.py", "line": 3,
        "explanation": "Explication détaillée du problème et de son contexte dans la PR.",
        "recommendation": "Remplacer l'appel par une version sans shell=True.",
    }  # fmt: skip
    return {**base, **extra}


def good_reports():
    sec = [finding("S1")]
    synthesis = {
        "decision": "human_review_required", "risk_level": "high",
        "executive_summary": "La PR introduit une injection de commande dans a.py ; correction à prévoir avant fusion.",
        "key_risks": ["high - titre S1"], "strengths": [],
        "correlated_findings": [
            {"agents": ["security"], "title": "titre S1", "description": "d", "files": ["a.py"],
             "severity": "high", "status": "new", "evidence": [], "impact": "Exécution de commandes arbitraires.",
             "recommendation": "Utiliser subprocess avec une liste d'arguments.", "finding_ids": ["S1"]}
        ],
        "recommendations": ["Remplacer shell=True par une liste d'arguments."],
        "agent_coverage": [
            {"agent": a, "status": "completed", "findings_count": 0, "files_analyzed": 1, "limitations": []}
            for a in ("dependency", "technical_debt", "security")
        ],
        "limitations": [], "total_findings": 1, "new_findings": 1, "modified_findings": 0,
        "existing_findings": 0, "fixed_findings": 0,
    }  # fmt: skip
    return {
        "dependency": {"result": {"findings": []}},
        "debt": {"findings": []},
        "security": {"findings": sec, "analysis_errors": []},
        "synthesis": {"result": synthesis, "degraded_agents": [], "llm_calls": 5},
    }


def test_complete_llm_review_passes():
    checks = check_review(good_reports(), mode="llm")
    assert exit_code(checks) == 0, [c for c in checks if c.status == "FAIL"]


def test_missing_explanation_and_recommendation_are_blocking():
    reports = good_reports()
    reports["security"]["findings"][0]["explanation"] = ""
    reports["security"]["findings"][0]["recommendation"] = ""
    found = statuses(check_review(reports, mode="llm"))
    assert found["C06"] == "FAIL" and found["C07"] == "FAIL"


def test_incomplete_synthesis_is_blocking():
    reports = good_reports()
    synth = reports["synthesis"]["result"]
    synth["recommendations"] = []
    synth["correlated_findings"][0]["recommendation"] = ""
    synth["executive_summary"] = ""
    found = statuses(check_review(reports, mode="llm"))
    assert found["C09"] == "FAIL" and found["C10"] == "FAIL" and found["C11"] == "FAIL"


def test_finding_missing_from_synthesis_and_lenient_decision_are_detected():
    reports = good_reports()
    synth = reports["synthesis"]["result"]
    synth["correlated_findings"] = []
    synth.update(total_findings=0, new_findings=0, decision="acceptable")
    found = statuses(check_review(reports, mode="llm"))
    assert found["C20"] == "FAIL" and found["C22"] == "FAIL"


def test_degraded_agent_or_partial_coverage_fails_llm_mode():
    reports = copy.deepcopy(good_reports())
    reports["synthesis"]["degraded_agents"] = ["security"]
    reports["synthesis"]["result"]["agent_coverage"][2]["status"] = "partial"
    found = statuses(check_review(reports, mode="llm"))
    assert found["C02"] == "FAIL" and found["C12"] == "FAIL"


def test_missing_report_files_are_reported(tmp_path):
    (tmp_path / "debt_x.json").write_text(json.dumps({"findings": []}), encoding="utf-8")
    checks = check_review(load_reports(tmp_path))
    assert checks[0].id == "C01" and checks[0].status == "FAIL"


def test_demo_ground_truth_mismatch_is_detected():
    reports = (
        good_reports()
    )  # contient une faille « titre S1 » : ne correspond pas à la PR 5 (FIXED attendu)
    found = statuses(check_review(reports, mode="llm", demo_pr=5))
    assert any(v == "FAIL" for k, v in found.items() if k.startswith("D-"))


def test_location_checks_detect_missing_file_and_line():
    reports = good_reports()
    reports["security"]["findings"][0]["file"] = ""
    reports["security"]["findings"][0]["line"] = None
    found = statuses(check_review(reports, mode="llm"))
    assert found["C14"] == "FAIL" and found["C14b"] == "FAIL"


def test_synthesis_without_files_is_blocking_and_without_exact_location_is_a_warning():
    reports = good_reports()
    found = statuses(check_review(reports, mode="llm"))
    assert found["C15"] == "PASS" and found["C15b"] == "WARN"  # pas de « Emplacement : … » fourni
    reports["synthesis"]["result"]["correlated_findings"][0]["files"] = []
    assert statuses(check_review(reports, mode="llm"))["C15"] == "FAIL"


def test_explanation_without_reference_to_file_or_symbol_is_a_warning():
    reports = good_reports()
    reports["security"]["findings"][0]["explanation"] = (
        "Cette construction est dangereuse et à éviter absolument."
    )
    assert statuses(check_review(reports, mode="llm"))["C16-security"] == "WARN"


def test_review_view_shows_where_explanation_and_fix():
    from src.evaluation.review_view import render_review

    text = render_review(good_reports())
    assert "Où : a.py:3" in text and "Explication :" in text and "Correction proposée :" in text
    assert "DÉCISION : human_review_required" in text and "Appels LLM : 5" in text
