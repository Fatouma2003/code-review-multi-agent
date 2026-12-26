"""Les 5 PR du dépôt de démonstration produisent les résultats attendus (vérité connue).

Exécute le VRAI workflow (vrais agents, vrai Semgrep avec règles locales), GitHub simulé depuis un
dépôt Git local, LLM hors ligne. Ignoré si Semgrep n'est pas installé.
"""

import pytest
from scripts.make_demo_pr_repo import build_demo_repo
from src.analyzers.security.semgrep_runner import semgrep_available
from tests.integration.demo_pr_support import review, summarize

HAS_SEMGREP = semgrep_available()
pytestmark = pytest.mark.skipif(not HAS_SEMGREP, reason="Semgrep non installé")


@pytest.fixture(scope="module")
def repo(tmp_path_factory):
    return build_demo_repo(tmp_path_factory.mktemp("demo") / "repo")


def run(repo, number, tmp_path, monkeypatch):
    state = review(repo, number, tmp_path, monkeypatch)
    return state, summarize(state)


def test_pr_a_new_vulnerabilities_and_complexity_are_detected(repo, tmp_path, monkeypatch):
    state, found = run(repo, 1, tmp_path, monkeypatch)
    assert found["dette"] == [
        ("NEW", "MEDIUM", "complexity", "shop/export.py", "Complexité excessive : classify")
    ]
    assert found["securite"] == [
        ("NEW", "HIGH", "injection", "shop/export.py", "eval usage"),
        ("NEW", "HIGH", "injection", "shop/export.py", "subprocess shell true"),
    ]
    assert found["dependance"] == []
    assert state["synthesis_report"]["decision"] in {"human_review_required", "changes_required"}


def test_pr_b_clean_change_reports_only_shifted_preexisting_debt(repo, tmp_path, monkeypatch):
    _, found = run(repo, 2, tmp_path, monkeypatch)
    assert found["dette"] == [
        (
            "EXISTING",
            "MEDIUM",
            "complexity",
            "shop/pricing.py",
            "Complexité excessive : legacy_discount",
        )
    ]
    assert found["securite"] == [] and found["dependance"] == []


def test_pr_c_rename_does_not_turn_existing_flaw_into_new_or_fixed(repo, tmp_path, monkeypatch):
    _, found = run(repo, 3, tmp_path, monkeypatch)
    assert found["securite"] == [
        ("EXISTING", "HIGH", "injection", "shop/helpers.py", "subprocess shell true")
    ]
    assert found["dette"] == [] and found["dependance"] == []


def test_pr_d_new_dependency_cycle_is_detected(repo, tmp_path, monkeypatch):
    _, found = run(repo, 4, tmp_path, monkeypatch)
    assert [(s, c) for s, _, c, _, _ in found["dependance"]] == [("NEW", "circular_dependency")]
    assert found["securite"] == [] and found["dette"] == []


def test_pr_e_fixed_flaw_is_reported_as_fixed(repo, tmp_path, monkeypatch):
    _, found = run(repo, 5, tmp_path, monkeypatch)
    assert found["securite"] == [
        ("FIXED", "HIGH", "injection", "shop/utils.py", "subprocess shell true")
    ]
    assert found["dette"] == [] and found["dependance"] == []


def test_pr_f_combined_scenario_covers_all_agents_and_statuses(repo, tmp_path, monkeypatch):
    state, found = run(repo, 6, tmp_path, monkeypatch)
    assert found["securite"] == [
        ("EXISTING", "HIGH", "injection", "shop/legacy.py", "eval usage"),
        ("FIXED", "HIGH", "injection", "shop/utils.py", "subprocess shell true"),
        ("NEW", "HIGH", "injection", "shop/export.py", "eval usage"),
        ("NEW", "HIGH", "injection", "shop/export.py", "subprocess shell true"),
    ]
    assert found["dette"] == [
        (
            "EXISTING",
            "MEDIUM",
            "complexity",
            "shop/pricing.py",
            "Complexité excessive : legacy_discount",
        ),
        ("NEW", "MEDIUM", "complexity", "shop/export.py", "Complexité excessive : classify"),
    ]
    assert [(s, c) for s, _, c, _, _ in found["dependance"]] == [("NEW", "circular_dependency")]
    assert state["synthesis_report"]["decision"] in {"human_review_required", "changes_required"}


def test_offline_mode_marks_llm_coverage_partial_and_never_acceptable(repo, tmp_path, monkeypatch):
    state, _ = run(repo, 5, tmp_path, monkeypatch)  # même la PR qui corrige une faille
    synthesis = state["synthesis_report"]
    coverage = {c["agent"]: c["status"] for c in synthesis["agent_coverage"]}
    # L'agent Dépendances n'a aucun constat à interpréter : aucun appel LLM n'est requis.
    assert coverage == {
        "dependency": "completed",
        "technical_debt": "partial",
        "security": "partial",
    }
    assert synthesis["decision"] != "acceptable"
    assert sorted(state["degraded_agents"]) == ["security", "technical_debt"]
    assert state["llm_calls"] == 0
