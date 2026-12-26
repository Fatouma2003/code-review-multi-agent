"""Sécurité du sous-processus Semgrep : environnement minimal sans secrets applicatifs."""

from __future__ import annotations

import json
from types import SimpleNamespace

from src.analyzers.security import semgrep_runner
from src.analyzers.security.models import SecurityRules
from src.analyzers.security.semgrep_runner import SemgrepRunner, safe_subprocess_env


def test_safe_subprocess_env_excludes_application_secrets(monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "AIza-secret-value")
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_secret_value")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-secret-value")
    monkeypatch.setenv("PATH", "C:/Windows/System32")

    env = safe_subprocess_env()

    assert "GOOGLE_API_KEY" not in env
    assert "GITHUB_TOKEN" not in env
    assert "OPENAI_API_KEY" not in env
    assert env["PATH"] == "C:/Windows/System32"
    assert env["SEMGREP_SEND_METRICS"] == "off"
    assert env["SEMGREP_ENABLE_VERSION_CHECK"] == "0"


def test_runner_passes_minimal_env_and_local_config(monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "AIza-secret-value")
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_secret_value")
    captured = {}

    def fake_run(command, **kwargs):
        captured["command"] = command
        captured["env"] = kwargs["env"]
        assert kwargs["shell"] is False
        return SimpleNamespace(
            returncode=0,
            stdout=json.dumps(
                {
                    "results": [],
                    "errors": [],
                    "paths": {"scanned": ["app.py"]},
                }
            ),
            stderr="",
        )

    monkeypatch.setattr(semgrep_runner, "semgrep_available", lambda: True)
    monkeypatch.setattr(semgrep_runner, "semgrep_executable", lambda: "semgrep")
    monkeypatch.setattr(semgrep_runner.subprocess, "run", fake_run)

    report = SemgrepRunner(SecurityRules()).run({"app.py": "print('ok')\n"})

    assert report["paths"]["scanned"] == ["app.py"]
    assert "GOOGLE_API_KEY" not in captured["env"]
    assert "GITHUB_TOKEN" not in captured["env"]
    assert captured["env"]["SEMGREP_SEND_METRICS"] == "off"
    assert "--metrics=off" in captured["command"]
    config_index = captured["command"].index("--config")
    assert captured["command"][config_index + 1].endswith("local_rules.yaml")
