import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.services.github_service import GitHubService, GitHubServiceError


def make_service():
    service = GitHubService.__new__(GitHubService)
    service.git_timeout_seconds = 10
    service.git_retry_attempts = 3
    service.git_retry_backoff_seconds = 0
    return service


def test_transient_errors_are_recognized():
    assert GitHubService._is_transient_git_error("fatal: early EOF")
    assert GitHubService._is_transient_git_error("Could not resolve host")
    assert not GitHubService._is_transient_git_error("Authentication failed")


def test_retries_transient_error(monkeypatch):
    service = make_service()
    calls = {"count": 0}

    def fake_run(*args, **kwargs):
        calls["count"] += 1
        if calls["count"] == 1:
            raise subprocess.CalledProcessError(128, args[0], stderr="fatal: early EOF")
        return SimpleNamespace(stdout="ok")

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert service._run_git_process(["git", "fetch"]).stdout == "ok"
    assert calls["count"] == 2


def test_does_not_retry_authentication_error(monkeypatch):
    service = make_service()
    calls = {"count": 0}

    def fake_run(*args, **kwargs):
        calls["count"] += 1
        raise subprocess.CalledProcessError(
            128, args[0], stderr="fatal: Authentication failed"
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(GitHubServiceError, match="Authentication failed"):
        service._run_git_process(["git", "fetch"])
    assert calls["count"] == 1


def test_retries_timeout(monkeypatch):
    service = make_service()
    calls = {"count": 0}

    def fake_run(*args, **kwargs):
        calls["count"] += 1
        if calls["count"] == 1:
            raise subprocess.TimeoutExpired(args[0], timeout=10)
        return SimpleNamespace(stdout=b"ok")

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert service._run_git_process(["git", "fetch"], text=False).stdout == b"ok"
    assert calls["count"] == 2


def git_command(repository_path, *args):
    return subprocess.run(
        ["git", "-C", str(repository_path), *args],
        capture_output=True,
        text=True,
        check=True,
    )


def test_repository_cache_create_reuse_and_clone(tmp_path):
    service = make_service()

    source = tmp_path / "source"
    remote = tmp_path / "remote.git"
    workspace_root = tmp_path / "workspaces"

    source.mkdir()
    subprocess.run(
        ["git", "init", "-b", "main", str(source)],
        capture_output=True, text=True, check=True,
    )
    git_command(source, "config", "user.name", "Cache Test")
    git_command(source, "config", "user.email", "cache-test@example.invalid")

    (source / "sample.txt").write_text(
        "cache integration test", encoding="utf-8"
    )
    git_command(source, "add", "sample.txt")
    git_command(source, "commit", "-m", "Initial commit")

    commit_sha = git_command(source, "rev-parse", "HEAD").stdout.strip()

    subprocess.run(
        ["git", "init", "--bare", str(remote)],
        capture_output=True, text=True, check=True,
    )
    git_command(source, "remote", "add", "origin", str(remote))
    git_command(source, "push", "origin", "main")
    git_command(source, "push", "origin", "HEAD:refs/pull/1/head")

    service.settings = SimpleNamespace(workspace_dir=str(workspace_root))
    service._repository_clone_url = lambda owner, repository: str(remote)

    cache = service._prepare_repository_cache(
        owner="owner",
        repository="repo",
        number=1,
        base_sha=commit_sha,
        head_sha=commit_sha,
        base_branch="main",
    )

    assert cache.exists()
    assert git_command(cache, "rev-parse", "--is-bare-repository").stdout.strip() == "true"
    assert git_command(cache, "remote", "get-url", "origin").stdout.strip() == str(remote)

    # V?rifier la r?utilisation du cache existant.
    second_cache = service._prepare_repository_cache(
        owner="owner",
        repository="repo",
        number=1,
        base_sha=commit_sha,
        head_sha=commit_sha,
        base_branch="main",
    )
    assert second_cache == cache

    # V?rifier que le workspace est un clone ind?pendant.
    workspace = service._clone_from_repository_cache(
        cache_path=cache,
        owner="owner",
        repository="repo",
        base_sha=commit_sha,
        workspace_name="pr_1",
    )

    assert workspace.exists()
    assert git_command(workspace, "rev-parse", "HEAD").stdout.strip() == commit_sha
    assert (workspace / "sample.txt").read_text(encoding="utf-8") == "cache integration test"
    assert git_command(workspace, "remote", "get-url", "origin").stdout.strip() == str(remote)


def test_repository_cache_refuses_wrong_remote_without_deleting_it(tmp_path):
    service = make_service()

    source = tmp_path / "source"
    remote = tmp_path / "remote.git"
    workspace_root = tmp_path / "workspaces"

    source.mkdir()
    subprocess.run(
        ["git", "init", "-b", "main", str(source)],
        capture_output=True, text=True, check=True,
    )
    git_command(source, "config", "user.name", "Cache Test")
    git_command(source, "config", "user.email", "cache-test@example.invalid")

    (source / "sample.txt").write_text("preserve cache", encoding="utf-8")
    git_command(source, "add", "sample.txt")
    git_command(source, "commit", "-m", "Initial commit")
    commit_sha = git_command(source, "rev-parse", "HEAD").stdout.strip()

    subprocess.run(
        ["git", "init", "--bare", str(remote)],
        capture_output=True, text=True, check=True,
    )
    git_command(source, "remote", "add", "origin", str(remote))
    git_command(source, "push", "origin", "main")
    git_command(source, "push", "origin", "HEAD:refs/pull/1/head")

    service.settings = SimpleNamespace(workspace_dir=str(workspace_root))
    service._repository_clone_url = lambda owner, repository: str(remote)

    cache = service._prepare_repository_cache(
        "owner", "repo", 1, commit_sha, commit_sha, "main"
    )

    git_command(
        cache, "remote", "set-url", "origin",
        "https://example.invalid/wrong.git",
    )

    with pytest.raises(GitHubServiceError, match="Le cache pointe vers"):
        service._prepare_repository_cache(
            "owner", "repo", 1, commit_sha, commit_sha, "main"
        )

    # Le cache suspect doit rester pr?sent pour inspection.
    assert cache.exists()
    assert (cache / "HEAD").exists()
