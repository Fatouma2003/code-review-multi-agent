import subprocess
from types import SimpleNamespace

import pytest
from src.language_engine.detector import LanguageDetector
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

    # Vérifier la r?utilisation du cache existant.
    second_cache = service._prepare_repository_cache(
        owner="owner",
        repository="repo",
        number=1,
        base_sha=commit_sha,
        head_sha=commit_sha,
        base_branch="main",
    )
    assert second_cache == cache

    # Vérifier que le workspace est un clone indépendant.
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


def test_changed_files_are_included_in_real_git_snapshots(tmp_path):
    service = make_service()
    service.detector = LanguageDetector()
    service.max_file_size_bytes = 1024 * 1024

    repository = tmp_path / "repository"
    repository.mkdir()

    subprocess.run(
        ["git", "init", "-b", "main", str(repository)],
        capture_output=True,
        text=True,
        check=True,
    )
    git_command(repository, "config", "user.name", "Snapshot Test")
    git_command(
        repository, "config", "user.email",
        "snapshot-test@example.invalid",
    )

    initial_files = {
        "src/app.py": "def version():\n    return 1\n",
        "package.json": '{"name": "snapshot-test", "version": "1.0.0"}\n',
        "README.md": "# Initial documentation\n",
        "src/deleted.py": "def obsolete():\n    return True\n",
        "src/old.js": "export function unchangedName() {\n    return 'same content';\n}\n",
        "src/mobile.kt": "fun platform() = \"android\"\n",
        "docs/unchanged.md": "# This file is unchanged\n",
    }

    for relative_path, content in initial_files.items():
        file_path = repository / relative_path
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_text(content, encoding="utf-8")

    git_command(repository, "add", "-A")
    git_command(repository, "commit", "-m", "BASE snapshot")
    base_sha = git_command(repository, "rev-parse", "HEAD").stdout.strip()

    # Modifications : source, configuration, documentation et Kotlin.
    (repository / "src/app.py").write_text(
        "def version():\n    return 2\n",
        encoding="utf-8",
    )
    (repository / "package.json").write_text(
        '{"name": "snapshot-test", "version": "2.0.0"}\n',
        encoding="utf-8",
    )
    (repository / "README.md").write_text(
        "# Updated documentation\n",
        encoding="utf-8",
    )
    (repository / "src/mobile.kt").write_text(
        "fun platform() = \"ios\"\n",
        encoding="utf-8",
    )

    # Ajout et suppression.
    (repository / "src/added.py").write_text(
        "# Completely unrelated newly introduced module\n"
        "class NewSubsystem:\n"
        "    def initialize_database_connection(self):\n"
        "        return {\"status\": \"initialized\", \"version\": 987654321}\n"
        "\n"
        "    def calculate_complex_value(self, first, second, third):\n"
        "        return (first ** 5) + (second * 1234567) - third\n",
        encoding="utf-8",
    )
    (repository / "src/deleted.py").unlink()

    # Renommage avec contenu identique pour permettre sa d?tection par Git.
    git_command(
        repository,
        "mv",
        "src/old.js",
        "src/new.js",
    )

    git_command(repository, "add", "-A")
    git_command(repository, "commit", "-m", "HEAD snapshot")
    head_sha = git_command(repository, "rev-parse", "HEAD").stdout.strip()

    changes = service.get_git_changed_files(
        repository,
        base_sha,
        head_sha,
    )

    changes_by_status = {
        (change["status"], change["filename"], change["previous_filename"])
        for change in changes
    }

    assert ("modified", "src/app.py", None) in changes_by_status
    assert ("modified", "package.json", None) in changes_by_status
    assert ("modified", "README.md", None) in changes_by_status
    assert ("modified", "src/mobile.kt", None) in changes_by_status
    assert ("added", "src/added.py", None) in changes_by_status
    assert ("removed", "src/deleted.py", None) in changes_by_status
    assert (
        "renamed",
        "src/new.js",
        "src/old.js",
    ) in changes_by_status

    changed_paths = set()
    for change in changes:
        if change.get("filename"):
            changed_paths.add(change["filename"])
        if change.get("previous_filename"):
            changed_paths.add(change["previous_filename"])

    snapshots = service.build_snapshots(
        repository,
        base_sha,
        head_sha,
        include_paths=sorted(changed_paths),
    )

    base_files = snapshots["base_files"]
    head_files = snapshots["head_files"]
    head_snapshot = snapshots["head_snapshot"]

    # Fichier source modifi? : pr?sent dans les deux versions.
    assert "src/app.py" in base_files
    assert "src/app.py" in head_files
    assert "return 1" in base_files["src/app.py"]
    assert "return 2" in head_files["src/app.py"]

    # Configuration modifi?e : pr?sente dans les deux snapshots.
    assert "package.json" in base_files
    assert "package.json" in head_files
    assert "1.0.0" in base_files["package.json"]
    assert "2.0.0" in head_files["package.json"]
    assert "package.json" in head_snapshot["project_config_files"]

    # Documentation modifi?e : récupérée malgr? son classement ignored.
    assert "README.md" in base_files
    assert "README.md" in head_files
    assert "Initial documentation" in base_files["README.md"]
    assert "Updated documentation" in head_files["README.md"]

    # Ajout : uniquement dans HEAD.
    assert "src/added.py" not in base_files
    assert "src/added.py" in head_files

    # Suppression : uniquement dans BASE.
    assert "src/deleted.py" in base_files
    assert "src/deleted.py" not in head_files

    # Renommage : ancien chemin dans BASE, nouveau dans HEAD.
    assert "src/old.js" in base_files
    assert "src/old.js" not in head_files
    assert "src/new.js" not in base_files
    assert "src/new.js" in head_files

    # Langage connu mais non pris en charge : contenu conservé.
    assert "src/mobile.kt" in base_files
    assert "src/mobile.kt" in head_files
    assert "src/mobile.kt" in head_snapshot["unsupported_files"]

    # Fichier non source inchang? : absent des deux contextes.
    assert "docs/unchanged.md" not in base_files
    assert "docs/unchanged.md" not in head_files

    # Les fichiers source restent class?s par langage.
    assert "src/app.py" in head_snapshot["files_by_language"]["python"]
    assert "src/added.py" in head_snapshot["files_by_language"]["python"]


class FakeResponse:
    def __init__(self, status_code=200, payload=None, headers=None):
        self.status_code = status_code
        self._payload = payload
        self.headers = headers or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            import requests

            raise requests.HTTPError(f"HTTP {self.status_code}")

    def json(self):
        return self._payload


def make_http_service(max_attempts=3, timeout=10):
    service = GitHubService.__new__(GitHubService)
    service.timeout = timeout
    service.github_retry_attempts = max_attempts
    service.github_retry_backoff_seconds = 0
    service.session = SimpleNamespace(get=None)
    return service


def test_http_get_retries_429_and_respects_retry_after(monkeypatch):
    service = make_http_service()
    responses = [
        FakeResponse(429, headers={"Retry-After": "1"}),
        FakeResponse(200, payload={"ok": True}),
    ]
    sleeps = []

    def fake_get(url, params=None, timeout=None):
        return responses.pop(0)

    service.session = SimpleNamespace(get=fake_get)
    monkeypatch.setattr("src.services.github_service.time.sleep", lambda s: sleeps.append(s))
    assert service._get("/repos/a/b/pulls/1") == {"ok": True}
    assert sleeps == [1.0]


def test_http_get_retries_5xx_then_succeeds(monkeypatch):
    service = make_http_service()
    responses = [FakeResponse(502), FakeResponse(503), FakeResponse(200, payload=[1])]
    calls = {"n": 0}

    def fake_get(url, params=None, timeout=None):
        calls["n"] += 1
        return responses.pop(0)

    service.session = SimpleNamespace(get=fake_get)
    monkeypatch.setattr("src.services.github_service.time.sleep", lambda s: None)
    assert service._get("/x") == [1]
    assert calls["n"] == 3


def test_http_get_does_not_retry_401(monkeypatch):
    service = make_http_service()
    calls = {"n": 0}

    def fake_get(url, params=None, timeout=None):
        calls["n"] += 1
        return FakeResponse(401)

    service.session = SimpleNamespace(get=fake_get)
    with pytest.raises(GitHubServiceError, match="Token GitHub invalide"):
        service._get("/x")
    assert calls["n"] == 1


def test_http_get_respects_rate_limit_reset_when_reasonable(monkeypatch):
    import time as time_module

    service = make_http_service(timeout=30)
    reset = int(time_module.time() + 2)
    responses = [
        FakeResponse(403, headers={"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": str(reset)}),
        FakeResponse(200, payload={"ok": 1}),
    ]
    sleeps = []
    service.session = SimpleNamespace(get=lambda url, params=None, timeout=None: responses.pop(0))
    monkeypatch.setattr("src.services.github_service.time.sleep", lambda s: sleeps.append(s))
    assert service._get("/x") == {"ok": 1}
    assert sleeps and sleeps[0] <= 30


def test_http_get_retries_network_error_then_raises(monkeypatch):
    import requests

    service = make_http_service(max_attempts=2)
    calls = {"n": 0}

    def fake_get(url, params=None, timeout=None):
        calls["n"] += 1
        raise requests.ConnectionError("boom")

    service.session = SimpleNamespace(get=fake_get)
    monkeypatch.setattr("src.services.github_service.time.sleep", lambda s: None)
    with pytest.raises(GitHubServiceError, match="Impossible de contacter GitHub"):
        service._get("/x")
    assert calls["n"] == 2
