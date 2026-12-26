"""Tests d'intégration de la résilience : isolation, parallélisme, délai et secrets."""

from __future__ import annotations

import json
import logging
import time

import pytest
from config.settings import Settings
from src.analyzers.security import analysis as security_analysis
from src.analyzers.security.semgrep_runner import SemgrepError
from src.orchestration import workflow

PR_URL = "https://github.com/octocat/demo/pull/42"
BASE_FILES = {"src/main.py": "def main(): return 1", "src/sec.py": "x = 1\n"}
HEAD_FILES = {"src/main.py": "def main(): return 2", "src/sec.py": "x = 2\n"}
CHANGES = [{"filename": "src/main.py", "status": "modified"}]
RAW_AWS = "AKIAABCDEFGHIJKLMNOP"
RAW_GH = "ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"


def make_settings(**overrides):
    values = {
        "_env_file": None,
        "github_token": "fake-token",
        "llm_provider": "gemini",
        "llm_model": "fake-model",
        "google_api_key": "fake-key",
    }
    values.update(overrides)
    return Settings(**values)


class FakeLLM:
    def __init__(self, max_calls=20):
        self.max_calls = max_calls
        self.calls = 0
        self.reserved_calls = 0
        self._reservation_active = False
        self.max_context_chars = 12000
        self.max_input_tokens = 12000
        self.max_output_tokens = 6000

    def reserve_initial_calls(self, count):
        if count > self.max_calls - self.calls:
            raise RuntimeError("Budget insuffisant pour la réservation.")
        self.reserved_calls = count
        self._reservation_active = True

    def complete(self, *args, **kwargs):
        raise AssertionError("Aucun appel LLM réel n'est attendu.")


class FakeGitHubService:
    def __init__(self, token=None):
        self.token = token

    def prepare_pull_request(self, pr_url, workspace_name=None):
        return {
            "git_changed_files": CHANGES,
            "pr": {"full_name": "octocat/demo"},
            "base_sha": "base123",
            "head_sha": "head456",
            "base_files": BASE_FILES,
            "head_files": HEAD_FILES,
            "files_by_language": {"python": 2},
            "unsupported_files": [],
        }

    def close(self):
        pass


def _agent(label, events):
    class Agent:
        def __init__(self, llm, *args, **kwargs):
            pass

        def prepare(self, base_files, head_files, changed_files=None):
            events.append(f"{label}_prepare")
            return {"prepared": label}

        def plan_interpretation(self, result):
            return [[]]

        def required_calls(self, planned_batches):
            return len(planned_batches)

        def interpret(self, result, planned_batches=None):
            events.append(label)
            return {"agent": label, "findings": []}

    return Agent


def _synthesizer(events):
    class FakeSynthesizer:
        def __init__(self, llm):
            pass

        def run(self, dependency_report, debt_report, security_report):
            events.append("synthesis")
            return {
                "decision": "acceptable",
                "risk_level": "low",
                "agent_coverage": [],
                "limitations": [],
            }

    return FakeSynthesizer


def _common_patches(monkeypatch, events, *, security_agent=None):
    monkeypatch.setattr(workflow, "get_llm", lambda settings: FakeLLM())
    monkeypatch.setattr(workflow, "GitHubService", FakeGitHubService)
    monkeypatch.setattr(workflow, "DependencyAgent", _agent("dependency", events))
    monkeypatch.setattr(workflow, "TechnicalDebtAgent", _agent("debt", events))
    if security_agent is not None:
        monkeypatch.setattr(workflow, "SecurityAgent", security_agent)
    else:
        monkeypatch.setattr(workflow, "SecurityAgent", _agent("security", events))
    monkeypatch.setattr(workflow, "SynthesizerAgent", _synthesizer(events))


def test_prepare_security_error_is_isolated(monkeypatch, tmp_path):
    events = []

    class FailingSecurityAgent:
        def __init__(self, llm):
            pass

        def prepare(self, base_files, head_files, changed_files=None):
            events.append("security_prepare")
            raise RuntimeError("Semgrep exploded")

        def plan_interpretation(self, result):
            raise AssertionError("La planification ne doit pas être appelée après échec.")

    _common_patches(monkeypatch, events, security_agent=FailingSecurityAgent)

    graph = workflow.create_review_graph(make_settings())
    state = graph.invoke({"pr_url": PR_URL, "output_dir": str(tmp_path)})

    assert "security_prepare" in events
    assert "security" not in events
    assert "dependency" in events and "debt" in events and "synthesis" in events
    assert state["failed_agents"] == ["security"]
    assert "security" in state["degraded_agents"]
    assert state["security_batches"] == []
    assert any(
        error["agent"] == "security" and error["stage"] == "prepare"
        for error in state["agent_errors"]
    )
    assert state["security_report"]["findings"] == []
    assert "SecurityAgent indisponible" in state["security_report"]["summary"]

    saved = {path.name for path in tmp_path.glob("*.json")}
    assert {
        "dependency_octocat_demo_42.json",
        "debt_octocat_demo_42.json",
        "security_octocat_demo_42.json",
        "synthesis_octocat_demo_42.json",
        "review_octocat_demo_42.json",
    } == saved


def test_parallel_branches_merge_state(monkeypatch, tmp_path):
    events = []

    class FailingDependency:
        def __init__(self, llm):
            pass

        def prepare(self, base_files, head_files, changed_files=None):
            events.append("dependency_prepare")
            raise RuntimeError("dependency down")

    class FailingSecurity:
        def __init__(self, llm):
            pass

        def prepare(self, base_files, head_files, changed_files=None):
            events.append("security_prepare")
            raise RuntimeError("security down")

    _common_patches(monkeypatch, events, security_agent=FailingSecurity)
    monkeypatch.setattr(workflow, "DependencyAgent", FailingDependency)

    graph = workflow.create_review_graph(make_settings())
    state = graph.invoke({"pr_url": PR_URL, "output_dir": str(tmp_path)})

    # Les écritures parallèles de listes sont fusionnées sans perte.
    assert set(state["failed_agents"]) == {"dependency", "security"}
    assert set(state["degraded_agents"]) == {"dependency", "security"}
    errors = {(error["agent"], error["stage"]) for error in state["agent_errors"]}
    assert errors == {("dependency", "prepare"), ("security", "prepare")}
    assert set(state["report_paths"]) == {"dependency", "debt", "security", "synthesis"}
    assert "debt" in events and "synthesis" in events
    for name in ("dependency", "debt", "security", "synthesis"):
        assert (tmp_path / f"{name}_octocat_demo_42.json").is_file()
    index = json.loads((tmp_path / "review_octocat_demo_42.json").read_text(encoding="utf-8"))
    assert index["status"] == "completed_with_degradation"
    assert set(index["degraded_agents"]) == {"dependency", "security"}


def test_global_timeout(monkeypatch, tmp_path):
    monkeypatch.setattr(workflow, "get_llm", lambda settings: FakeLLM())
    graph = workflow.create_review_graph(make_settings())

    with pytest.raises(workflow.ReviewTimeoutError, match="Délai global d'analyse dépassé"):
        graph.invoke(
            {
                "pr_url": PR_URL,
                "output_dir": str(tmp_path),
                "started_at": time.time() - 10,
                "deadline_ts": time.time() - 1,
            }
        )

    assert list(tmp_path.iterdir()) == []


def test_workflow_degrades_when_semgrep_is_missing(monkeypatch, tmp_path):
    events = []
    real_analyzer_class = security_analysis.SecurityAnalyzer

    class MissingSemgrepRunner:
        def __init__(self, rules=None):
            pass

        def run(self, files):
            raise SemgrepError(
                "Exécutable Semgrep introuvable : installez l'option [security] "
                "(pip install semgrep) ou désactivez l'analyse Semgrep."
            )

    def analyzer_factory(rules=None):
        return real_analyzer_class(rules=rules, runner=MissingSemgrepRunner(rules))

    # Utilise le vrai SecurityAgent avec un analyseur dont Semgrep est absent.
    monkeypatch.setattr(workflow, "SecurityAnalyzer", analyzer_factory)
    _common_patches(monkeypatch, events, security_agent=workflow.SecurityAgent)

    graph = workflow.create_review_graph(make_settings())
    state = graph.invoke({"pr_url": PR_URL, "output_dir": str(tmp_path)})

    assert "security" not in events
    assert state["failed_agents"] == ["security"]
    assert "security" in state["degraded_agents"]
    assert state["security_batches"] == []
    report = state["security_report"]
    assert report["findings"] == []
    assert any("Semgrep introuvable" in error for error in report["analysis_errors"])
    assert any(
        error["agent"] == "security" and error["type"] == "SecurityUnavailable"
        for error in state["agent_errors"]
    )
    assert "synthesis" in events


def test_workflow_uses_local_semgrep_rules_by_default(monkeypatch, tmp_path):
    events = []
    captured = {}

    class CapturingSecurityAgent:
        def __init__(self, llm, analyzer=None):
            captured["analyzer"] = analyzer

        def prepare(self, base_files, head_files, changed_files=None):
            events.append("security_prepare")
            return {"prepared": "security"}

        def plan_interpretation(self, result):
            return []

        def required_calls(self, planned_batches):
            return len(planned_batches)

        def interpret(self, result, planned_batches=None):
            events.append("security")
            return {"agent": "security", "findings": []}

    _common_patches(monkeypatch, events, security_agent=CapturingSecurityAgent)

    graph = workflow.create_review_graph(make_settings())
    graph.invoke({"pr_url": PR_URL, "output_dir": str(tmp_path)})

    rules = captured["analyzer"].rules
    assert rules.configured_rules() == ["config/semgrep/local_rules.yaml"]
    assert rules.max_file_size_kb == make_settings().max_file_size_kb
    assert rules.semgrep_timeout_seconds == make_settings().tool_timeout_seconds


def test_workflow_honours_explicit_semgrep_configs(monkeypatch, tmp_path):
    events = []
    captured = {}

    class CapturingSecurityAgent:
        def __init__(self, llm, analyzer=None):
            captured["analyzer"] = analyzer

        def prepare(self, base_files, head_files, changed_files=None):
            return {"prepared": "security"}

        def plan_interpretation(self, result):
            return []

        def required_calls(self, planned_batches):
            return len(planned_batches)

        def interpret(self, result, planned_batches=None):
            return {"agent": "security", "findings": []}

    _common_patches(monkeypatch, events, security_agent=CapturingSecurityAgent)

    graph = workflow.create_review_graph(
        make_settings(semgrep_configs="p/secrets, p/security-audit")
    )
    graph.invoke({"pr_url": PR_URL, "output_dir": str(tmp_path)})

    assert captured["analyzer"].rules.configured_rules() == [
        "p/secrets",
        "p/security-audit",
    ]


def test_workflow_never_leaks_secrets_in_logs_or_reports(monkeypatch, tmp_path, caplog):
    events = []
    caplog.set_level(logging.DEBUG)

    class LeakyDependency:
        def __init__(self, llm):
            pass

        def prepare(self, base_files, head_files, changed_files=None):
            return {"prepared": "dependency"}

        def plan_interpretation(self, result):
            return [[]]

        def required_calls(self, planned_batches):
            return len(planned_batches)

        def interpret(self, result, planned_batches=None):
            logging.getLogger("src.fake").info("fuite de log AWS=%s GH=%s", RAW_AWS, RAW_GH)
            try:
                raise RuntimeError(f"boom {RAW_AWS}")
            except RuntimeError:
                logging.getLogger("src.fake").exception("trace with secret")
            return {
                "agent": "dependency",
                "findings": [
                    {
                        "id": "DEP-1",
                        "file": "src/a.py",
                        "evidence": f"AWS={RAW_AWS} token={RAW_GH}",
                        "description": f"Bearer {RAW_GH}",
                    }
                ],
            }

    class LeakySecurity:
        def __init__(self, llm):
            pass

        def prepare(self, base_files, head_files, changed_files=None):
            raise RuntimeError(f"Semgrep secret={RAW_AWS}")

        def plan_interpretation(self, result):
            return []

    class LeakySynth:
        def __init__(self, llm):
            pass

        def run(self, dependency_report, debt_report, security_report):
            return {
                "decision": "acceptable",
                "risk_level": "low",
                "summary": f"clé {RAW_AWS} jeton {RAW_GH}",
                "agent_coverage": [],
                "limitations": [],
            }

    _common_patches(monkeypatch, events, security_agent=LeakySecurity)
    monkeypatch.setattr(workflow, "DependencyAgent", LeakyDependency)
    monkeypatch.setattr(workflow, "SynthesizerAgent", LeakySynth)

    graph = workflow.create_review_graph(make_settings())
    graph.invoke({"pr_url": PR_URL, "output_dir": str(tmp_path)})

    assert RAW_AWS not in caplog.text
    assert RAW_GH not in caplog.text
    assert "[REDACTED]" in caplog.text

    persisted = "\n".join(
        path.read_text(encoding="utf-8") for path in tmp_path.glob("*.json")
    )
    assert RAW_AWS not in persisted
    assert RAW_GH not in persisted
    assert "[REDACTED]" in persisted
