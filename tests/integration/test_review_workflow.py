import json

import pytest
from config.settings import Settings
from src.orchestration import workflow

PR_URL = "https://github.com/octocat/demo/pull/42"

BASE_FILES = {
    "src/main.py": "def main(): return 1",
    "src/utils.js": "export const value = 1;",
}

HEAD_FILES = {
    "src/main.py": "def main(): return 2",
    "src/utils.js": "export const value = 2;",
}

CHANGES = [
    {"filename": "src/main.py", "status": "modified"},
    {
        "filename": "src/new_name.js",
        "previous_filename": "src/old_name.js",
        "status": "renamed",
    },
]


def make_settings():
    return Settings(
        _env_file=None,
        github_token="fake-token",
        llm_provider="gemini",
        llm_model="fake-model",
        google_api_key="fake-key",
    )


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
        if not isinstance(count, int) or isinstance(count, bool) or count < 0:
            raise ValueError("Nombre de réservations invalide.")

        if self._reservation_active:
            raise RuntimeError("Une réservation est déjà active.")

        available = self.max_calls - self.calls

        if count > available:
            raise RuntimeError("Budget insuffisant pour la réservation.")

        self.reserved_calls = count
        self._reservation_active = True

    def complete(self, *args, **kwargs):
        raise AssertionError(
            "Un appel LLM est interdit dans ces tests d'int?gration."
        )


def install_success_mocks(monkeypatch, max_calls=20):
    events = []
    calls = {}
    fake_llm = FakeLLM(max_calls=max_calls)

    dependency_report = {"agent": "dependency", "findings": []}
    debt_report = {"agent": "debt", "findings": []}
    security_report = {"agent": "security", "findings": []}
    synthesis_report = {"decision": "acceptable", "risk_level": "low"}

    prepared_data = {
        "git_changed_files": CHANGES,
        "pr": {"full_name": "octocat/demo"},
        "base_sha": "base123",
        "head_sha": "head456",
        "base_files": BASE_FILES,
        "head_files": HEAD_FILES,
        "files_by_language": {"python": 1, "javascript": 1},
        "unsupported_files": [],
    }

    class FakeGitHubService:
        def __init__(self, token=None):
            calls["github_token"] = token
            events.append("github_init")

        def prepare_pull_request(self, pr_url, workspace_name=None):
            events.append("prepare_pr")
            calls["pr_url"] = pr_url
            calls["workspace_name"] = workspace_name
            return prepared_data

        def close(self):
            events.append("github_close")

    class FakeDependencyAgent:
        def __init__(self, llm):
            assert llm is fake_llm

        def prepare(self, base_files, head_files, changed_files=None):
            events.append("dependency_prepare")
            calls["dependency"] = {
                "base_files": base_files,
                "head_files": head_files,
                "changed_files": changed_files,
            }
            return {"prepared": "dependency"}

        def interpret(self, result):
            assert result == {"prepared": "dependency"}
            events.append("dependency")
            return dependency_report

    class FakeTechnicalDebtAgent:
        def __init__(self, llm):
            assert llm is fake_llm

        def prepare(self, base_files, head_files, changed_files=None):
            events.append("debt_prepare")
            calls["debt"] = {
                "base_files": base_files,
                "head_files": head_files,
                "changed_files": changed_files,
            }
            return {"prepared": "debt"}

        def plan_interpretation(self, result):
            assert result == {"prepared": "debt"}
            events.append("debt_plan")
            return [[]]

        def required_calls(self, planned_batches):
            assert planned_batches == [[]]
            return len(planned_batches)

        def interpret(self, result, planned_batches=None):
            assert result == {"prepared": "debt"}
            assert planned_batches == [[]]
            events.append("debt")
            return debt_report

    class FakeSecurityAgent:
        def __init__(self, llm):
            assert llm is fake_llm

        def prepare(self, base_files, head_files, changed_files=None):
            events.append("security_prepare")
            calls["security"] = {
                "base_files": base_files,
                "head_files": head_files,
                "changed_files": changed_files,
            }
            return {"prepared": "security"}

        def required_calls(self, result):
            assert result == {"prepared": "security"}
            return 0

        def interpret(self, result):
            assert result == {"prepared": "security"}
            events.append("security")
            return security_report

    class FakeSynthesizerAgent:
        def __init__(self, llm):
            assert llm is fake_llm

        def run(
            self,
            dependency_report,
            debt_report,
            security_report,
        ):
            events.append("synthesis")
            calls["synthesis"] = {
                "dependency": dependency_report,
                "debt": debt_report,
                "security": security_report,
            }
            return synthesis_report

    monkeypatch.setattr(
        workflow, "get_llm", lambda settings: fake_llm
    )
    monkeypatch.setattr(
        workflow, "GitHubService", FakeGitHubService
    )
    monkeypatch.setattr(
        workflow, "DependencyAgent", FakeDependencyAgent
    )
    monkeypatch.setattr(
        workflow, "TechnicalDebtAgent", FakeTechnicalDebtAgent
    )
    monkeypatch.setattr(
        workflow, "SecurityAgent", FakeSecurityAgent
    )
    monkeypatch.setattr(
        workflow, "SynthesizerAgent", FakeSynthesizerAgent
    )

    return events, calls, prepared_data, {
        "dependency": dependency_report,
        "debt": debt_report,
        "security": security_report,
        "synthesis": synthesis_report,
    }


def test_full_workflow_executes_all_agents_and_saves_reports(
    monkeypatch, tmp_path
):
    events, calls, _, expected_reports = install_success_mocks(
        monkeypatch
    )

    graph = workflow.create_review_graph(make_settings())

    result = graph.invoke({
        "pr_url": PR_URL,
        "workspace_name": "test-workspace",
        "output_dir": str(tmp_path),
    })

    # Les branches parallèles peuvent s'exécuter dans un ordre quelconque :
    # on vérifie les phases, pas un ordre séquentiel artificiel.
    assert events[:3] == ["github_init", "prepare_pr", "github_close"]
    assert set(events[3:7]) == {
        "dependency_prepare",
        "debt_prepare",
        "debt_plan",
        "security_prepare",
    }
    assert set(events[7:10]) == {"dependency", "debt", "security"}
    assert events[10:] == ["synthesis"]

    assert calls["pr_url"] == PR_URL
    assert calls["workspace_name"] == "test-workspace"
    assert calls["github_token"] == "fake-token"

    assert set(result["changed_files"]) == {
        "src/main.py",
        "src/new_name.js",
        "src/old_name.js",
    }

    assert result["metadata"]["repository"] == "octocat/demo"
    assert result["metadata"]["base_commit"] == "base123"
    assert result["metadata"]["head_commit"] == "head456"
    assert result["metadata"]["changed_files_count"] == 2

    assert result["synthesis_report"] == expected_reports["synthesis"]

    assert set(result["report_paths"]) == {
        "dependency",
        "debt",
        "security",
        "synthesis",
    }

    for name in [
        "dependency",
        "debt",
        "security",
        "synthesis",
    ]:
        report_path = result["report_paths"][name]

        assert report_path.endswith(
            f"{name}_octocat_demo_42.json"
        )

        with open(report_path, encoding="utf-8") as file:
            saved_report = json.load(file)

        assert saved_report["repository"] == "octocat/demo"

    with open(
        result["report_paths"]["dependency"],
        encoding="utf-8",
    ) as file:
        saved_dependency = json.load(file)

    assert saved_dependency["result"] == expected_reports["dependency"]


def test_all_three_agents_receive_identical_file_scope(
    monkeypatch, tmp_path
):
    _, calls, _, _ = install_success_mocks(monkeypatch)

    graph = workflow.create_review_graph(make_settings())

    graph.invoke({
        "pr_url": PR_URL,
        "output_dir": str(tmp_path),
    })

    dependency = calls["dependency"]
    debt = calls["debt"]
    security = calls["security"]

    for agent_call in [debt, security]:
        assert agent_call["base_files"] == dependency["base_files"]
        assert agent_call["head_files"] == dependency["head_files"]
        assert agent_call["changed_files"] == dependency["changed_files"]

    assert dependency["base_files"] == BASE_FILES
    assert dependency["head_files"] == HEAD_FILES

    assert dependency["changed_files"] == {
        "src/main.py",
        "src/new_name.js",
        "src/old_name.js",
    }


def test_synthesizer_receives_the_three_agent_reports(
    monkeypatch, tmp_path
):
    _, calls, _, expected_reports = install_success_mocks(
        monkeypatch
    )

    graph = workflow.create_review_graph(make_settings())

    graph.invoke({
        "pr_url": PR_URL,
        "output_dir": str(tmp_path),
    })

    assert calls["synthesis"] == {
        "dependency": expected_reports["dependency"],
        "debt": expected_reports["debt"],
        "security": expected_reports["security"],
    }


def test_graph_creation_fails_when_llm_is_unavailable(monkeypatch):
    monkeypatch.setattr(
        workflow, "get_llm", lambda settings: None
    )

    with pytest.raises(RuntimeError, match="Gemini non configure"):
        workflow.create_review_graph(make_settings())


def test_github_service_is_closed_when_pr_preparation_fails(
    monkeypatch, tmp_path
):
    events = []

    class FakeGitHubService:
        def __init__(self, token=None):
            events.append("init")

        def prepare_pull_request(self, pr_url, workspace_name=None):
            events.append("prepare")
            raise RuntimeError("GitHub preparation failed")

        def close(self):
            events.append("close")

    monkeypatch.setattr(
        workflow, "get_llm", lambda settings: FakeLLM()
    )
    monkeypatch.setattr(
        workflow, "GitHubService", FakeGitHubService
    )

    graph = workflow.create_review_graph(make_settings())

    with pytest.raises(RuntimeError, match="GitHub preparation failed"):
        graph.invoke({
            "pr_url": PR_URL,
            "output_dir": str(tmp_path),
        })

    assert events == ["init", "prepare", "close"]
    assert list(tmp_path.iterdir()) == []


def test_dependency_agent_failure_is_isolated(monkeypatch, tmp_path):
    events = []

    class FakeGitHubService:
        def __init__(self, token=None):
            pass

        def prepare_pull_request(self, pr_url, workspace_name=None):
            return {
                "git_changed_files": CHANGES,
                "pr": {"full_name": "octocat/demo"},
                "base_sha": "base123",
                "head_sha": "head456",
                "base_files": BASE_FILES,
                "head_files": HEAD_FILES,
            }

        def close(self):
            pass

    class FailingDependencyAgent:
        def __init__(self, llm):
            pass

        def prepare(self, base_files, head_files, changed_files=None):
            events.append("dependency_prepare")
            raise RuntimeError("Dependency analysis failed")

    class FakeAgent:
        label = "agent"

        def __init__(self, llm):
            pass

        def prepare(self, base_files, head_files, changed_files=None):
            events.append(f"{self.label}_prepare")
            return {"prepared": self.label}

        def plan_interpretation(self, result):
            return []

        def required_calls(self, planned_batches):
            return len(planned_batches)

        def interpret(self, result, planned_batches=None):
            events.append(self.label)
            return {"agent": self.label, "findings": []}

    class FakeDebtAgent(FakeAgent):
        label = "debt"

    class FakeSecurityAgent(FakeAgent):
        label = "security"

    class FakeSynthesizerAgent:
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

    monkeypatch.setattr(workflow, "get_llm", lambda settings: FakeLLM())
    monkeypatch.setattr(workflow, "GitHubService", FakeGitHubService)
    monkeypatch.setattr(workflow, "DependencyAgent", FailingDependencyAgent)
    monkeypatch.setattr(workflow, "TechnicalDebtAgent", FakeDebtAgent)
    monkeypatch.setattr(workflow, "SecurityAgent", FakeSecurityAgent)
    monkeypatch.setattr(workflow, "SynthesizerAgent", FakeSynthesizerAgent)

    graph = workflow.create_review_graph(make_settings())
    state = graph.invoke({"pr_url": PR_URL, "output_dir": str(tmp_path)})

    assert "dependency_prepare" in events
    assert "synthesis" in events
    assert "dependency" not in events
    assert state["failed_agents"] == ["dependency"]
    assert "dependency" in state["degraded_agents"]
    assert any(error["agent"] == "dependency" and error["stage"] == "prepare" for error in state["agent_errors"])

    saved = {p.name for p in tmp_path.glob("*.json")}
    assert {
        "dependency_octocat_demo_42.json",
        "debt_octocat_demo_42.json",
        "security_octocat_demo_42.json",
        "synthesis_octocat_demo_42.json",
        "review_octocat_demo_42.json",
    } == saved
    index = json.loads((tmp_path / "review_octocat_demo_42.json").read_text(encoding="utf-8"))
    assert index["status"] == "completed_with_degradation"
    assert index["degraded_agents"] == ["dependency"]


def test_insufficient_budget_degrades_instead_of_failing(monkeypatch, tmp_path):
    events, _, _, _ = install_success_mocks(monkeypatch, max_calls=2)

    graph = workflow.create_review_graph(make_settings())
    state = graph.invoke({
        "pr_url": PR_URL,
        "output_dir": str(tmp_path),
    })

    # Besoins : dependency=1, dette=1, sécurité=0, synthèse=1 (total 3) pour 2 disponibles.
    # Priorité déterministe : dette + synthèse financées, dependency non financé et dégradé.
    assert state["budget_plan"]["funded"] == ["technical_debt", "synthesizer"]
    assert state["budget_unfunded_agents"] == ["dependency"]
    assert state["budget_plan"]["reserved"] == 2
    assert "dependency" in state["degraded_agents"]

    assert "dependency" not in events
    assert "debt" in events
    assert "security" in events
    assert "synthesis" in events

    saved = {p.name for p in tmp_path.glob("*.json")}
    assert {
        "dependency_octocat_demo_42.json",
        "debt_octocat_demo_42.json",
        "security_octocat_demo_42.json",
        "synthesis_octocat_demo_42.json",
        "review_octocat_demo_42.json",
    } == saved
    index = json.loads((tmp_path / "review_octocat_demo_42.json").read_text(encoding="utf-8"))
    assert index["status"] == "completed_with_degradation"
    assert index["budget_unfunded_agents"] == ["dependency"]
