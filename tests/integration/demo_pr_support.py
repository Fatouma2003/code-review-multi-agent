"""Rejoue les PR du dépôt de démonstration dans le vrai workflow (GitHub simulé, LLM hors ligne)."""

from __future__ import annotations

import subprocess
from pathlib import Path

from config.settings import Settings
from src.orchestration import workflow
from src.services.llm_service import OfflineLLM

LOCAL_RULES = str(Path(__file__).resolve().parents[2] / "config" / "semgrep" / "local_rules.yaml")
PR_NUMBERS = {
    1: "pr-a-vuln-complexity",
    2: "pr-b-clean-refactor",
    3: "pr-c-rename",
    4: "pr-d-cycle",
    5: "pr-e-fix",
    6: "pr-f-all-agents",
}


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=repo, capture_output=True, text=True, check=True
    ).stdout


def _py_files(repo: Path, ref: str) -> dict[str, str]:
    names = [
        n for n in _git(repo, "ls-tree", "-r", "--name-only", ref).split("\n") if n.endswith(".py")
    ]
    return {n: _git(repo, "show", f"{ref}:{n}") for n in names}


def _changes(repo: Path, branch: str) -> list[dict]:
    out = []
    for line in _git(repo, "diff", "--name-status", "-M", f"main...{branch}").splitlines():
        parts = line.split("\t")
        code = parts[0][0]
        if code == "R":
            out.append({"status": "renamed", "previous_filename": parts[1], "filename": parts[2]})
        elif code == "A":
            out.append({"status": "added", "filename": parts[1]})
        elif code == "D":
            out.append({"status": "removed", "filename": parts[1]})
        else:
            out.append({"status": "modified", "filename": parts[1]})
    return out


def make_fake_github(repo: Path):
    class FakeGitHub:
        def __init__(self, token=None):
            pass

        def prepare_pull_request(self, pr_url, workspace_name=None):
            number = int(pr_url.rstrip("/").split("/")[-1])
            branch = PR_NUMBERS[number]
            return {
                "git_changed_files": _changes(repo, branch),
                "pr": {"full_name": "demo/shop"},
                "base_sha": "main",
                "head_sha": branch,
                "base_files": _py_files(repo, "main"),
                "head_files": _py_files(repo, branch),
                "base_snapshot": {},
                "head_snapshot": {},
                "files_by_language": {"python": 1},
                "unsupported_files": [],
            }

        def close(self):
            pass

    return FakeGitHub


def review(repo: Path, number: int, out_dir: Path, monkeypatch) -> dict:
    monkeypatch.setattr(workflow, "GitHubService", make_fake_github(repo))
    settings = Settings(
        _env_file=None,
        github_token="x",
        llm_model="offline",
        google_api_key="x",
        semgrep_configs=LOCAL_RULES,
    )
    graph = workflow.create_review_graph(settings, llm=OfflineLLM())
    return graph.invoke(
        {"pr_url": f"https://github.com/demo/shop/pull/{number}", "output_dir": str(out_dir)}
    )


def summarize(state: dict) -> dict[str, list[tuple]]:
    out = {}
    for name, key in (
        ("dependance", "dependency_report"),
        ("dette", "debt_report"),
        ("securite", "security_report"),
    ):
        findings = state[key]["findings"]
        out[name] = sorted(
            (f["status"], f["severity"], f["category"], f["file"], f["title"]) for f in findings
        )
    return out
