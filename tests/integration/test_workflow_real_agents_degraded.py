"""Workflow complet avec les VRAIS agents, un LLM hors service et un GitHub simulé.

Prouve que : (1) la revue aboutit malgré l'échec du LLM, (2) les rapports sont sauvegardés,
(3) la décision respecte les faits, (4) un fichier renommé ne produit pas de faux NEW/FIXED.
"""

import json

from config.settings import Settings
from src.agents.security_agent.agent import SecurityAgent
from src.analyzers.security.analysis import SecurityAnalyzer
from src.orchestration import workflow
from src.services.llm_service import BaseLLM, LLMError

PR_URL = "https://github.com/octocat/demo/pull/7"


def heavy(name, branches=14):
    body = "".join(f"    if x == {i}:\n        x += {i}\n" for i in range(branches))
    return f"def {name}(x):\n{body}    return x\n"


BASE_FILES = {
    "pkg/old_name.py": heavy("legacy"),
    "pkg/main.py": "def main():\n    return 1\n",
}
HEAD_FILES = {
    "pkg/new_name.py": heavy("legacy"),  # renommé sans modification
    "pkg/main.py": "def main():\n    return 1\n\n\n" + heavy("brand_new"),
}
CHANGES = [
    {"filename": "pkg/new_name.py", "previous_filename": "pkg/old_name.py", "status": "renamed"},
    {"filename": "pkg/main.py", "status": "modified"},
]


class DownLLM(BaseLLM):
    def _complete(self, system, prompt, max_tokens):
        raise LLMError("service indisponible")


class FakeRunner:
    def __init__(self):
        self.reports = [
            [],
            [
                {
                    "check_id": "python.lang.security.audit.eval-detected",
                    "path": "pkg/main.py",
                    "start": {"line": 9},
                    "end": {"line": 9},
                    "extra": {
                        "severity": "ERROR",
                        "message": "eval détecté",
                        "lines": "eval(user_input)",
                        "metadata": {},
                    },
                }
            ],
        ]

    def run(self, files):
        return {"results": self.reports.pop(0), "errors": [], "paths": {"scanned": list(files)}}


class FakeGitHubService:
    def __init__(self, token=None):
        pass

    def prepare_pull_request(self, pr_url, workspace_name=None):
        return {
            "git_changed_files": CHANGES,
            "pr": {"full_name": "octocat/demo"},
            "base_sha": "b",
            "head_sha": "h",
            "base_files": BASE_FILES,
            "head_files": HEAD_FILES,
            "base_snapshot": {"oversized_files": [], "binary_files": [], "extraction_errors": []},
            "head_snapshot": {
                "oversized_files": [{"path": "data/huge.py", "size": 900000}],
                "binary_files": [],
                "extraction_errors": [],
            },
            "files_by_language": {"python": 2},
            "unsupported_files": [],
        }

    def close(self):
        pass


def test_review_completes_with_llm_down_and_keeps_deterministic_facts(monkeypatch, tmp_path):
    llm = DownLLM(max_calls=20)
    monkeypatch.setattr(workflow, "get_llm", lambda settings: llm)
    monkeypatch.setattr(workflow, "GitHubService", FakeGitHubService)

    # Semgrep n'est pas exécuté : un exécuteur simulé fournit une alerte HIGH présente seulement
    # côté HEAD.
    def make_security(llm, **kwargs):
        return SecurityAgent(llm=llm, analyzer=SecurityAnalyzer(runner=FakeRunner()))

    monkeypatch.setattr(workflow, "SecurityAgent", make_security)

    settings = Settings(_env_file=None, github_token="x", llm_model="fake", google_api_key="fake")
    graph = workflow.create_review_graph(settings)
    state = graph.invoke({"pr_url": PR_URL, "output_dir": str(tmp_path)})

    assert sorted(state["degraded_agents"]) == ["security", "technical_debt"]

    debt = state["debt_report"]["findings"]
    complexity = [f for f in debt if f["category"] == "complexity"]
    by_title = {f["title"]: f["status"] for f in complexity}
    assert by_title["Complexité excessive : brand_new"] == "NEW"
    assert (
        by_title["Complexité excessive : legacy"] == "EXISTING"
    )  # renommage : pas de faux NEW/FIXED
    assert not [f for f in debt if f["status"] == "FIXED"]

    synthesis = state["synthesis_report"]
    assert synthesis["decision"] == "human_review_required"
    assert any("repli déterministe" in x for x in synthesis["limitations"])
    assert any("data/huge.py" in x for x in synthesis["limitations"])
    coverage = {c["agent"]: c["status"] for c in synthesis["agent_coverage"]}
    assert set(coverage.values()) == {"partial"}

    saved = {p.name for p in tmp_path.glob("*.json")}
    assert saved == {
        "dependency_octocat_demo_7.json",
        "debt_octocat_demo_7.json",
        "security_octocat_demo_7.json",
        "synthesis_octocat_demo_7.json",
        "review_octocat_demo_7.json",
    }
    payload = json.loads((tmp_path / "synthesis_octocat_demo_7.json").read_text(encoding="utf-8"))
    assert payload["renamed_files"] == {"pkg/old_name.py": "pkg/new_name.py"}
    assert sorted(payload["degraded_agents"]) == ["security", "technical_debt"]
