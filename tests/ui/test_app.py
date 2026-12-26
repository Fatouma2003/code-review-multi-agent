"""Tests de l'interface Flask avec un runner factice (aucun appel externe)."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from src.ui import create_app
from src.ui.jobs import JobRegistry

from tests.ui.auth_test_support import register_user

PR_URL = "https://github.com/demo/shop/pull/42"
SLUG = "demo_shop_42"


def _settings(tmp_path: Path):
    return SimpleNamespace(
        reports_dir=str(tmp_path / "reports"),
        github_token="ghp_SUPERSECRETTOKEN0123456789ABCDEF",
        google_api_key="AIzaSUPERSECRETGOOGLEKEY012345678901234",
    )


def _write_reports(output_dir: str, summary: str = "Synthèse valide.") -> dict:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    slug = out.name
    payloads = {
        "dependency": {"agent": "dependency", "findings": []},
        "debt": {"agent": "technical_debt", "findings": []},
        "security": {"agent": "security", "findings": []},
        "synthesis": {
            "agent": "synthesizer",
            "decision": "changes_required",
            "risk_level": "high",
            "summary": summary,
            "findings": [],
            "agent_coverage": [],
        },
    }
    paths = {}
    for name, payload in payloads.items():
        path = out / f"{name}_{slug}.json"
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        paths[name] = str(path.resolve())
    return paths


def make_fake_runner(*, fail_message: str | None = None, block: bool = False):
    calls: list[dict] = []
    started = threading.Event()
    release = threading.Event()
    if not block:
        release.set()

    def runner(**kwargs):
        calls.append(kwargs)
        started.set()
        release.wait(timeout=5)
        if fail_message is not None:
            raise RuntimeError(fail_message)
        paths = _write_reports(kwargs["output_dir"])
        return {
            "report_paths": paths,
            "degraded_agents": ["security"],
            "llm_calls": 4,
            "review_index": {"llm_calls": 4, "degraded_agents": ["security"]},
        }

    runner.calls = calls
    runner.started = started
    runner.release = release
    return runner


def wait_job(registry: JobRegistry, job_id: str, timeout: float = 5.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        job = registry.get(job_id)
        if job and job["status"] in ("done", "error"):
            return job
        time.sleep(0.02)
    raise AssertionError(f"job {job_id} non terminé dans le délai imparti")


def submit(client, **data):
    payload = {"pr_url": PR_URL, "workspace_name": "", "max_llm_calls": "", **data}
    return client.post("/reviews", data=payload)


def job_id_from(response) -> str:
    location = response.headers["Location"]
    return location.rstrip("/").split("/")[-1]


def test_home_page_contains_form(tmp_path):
    app = create_app(settings=_settings(tmp_path), runner=make_fake_runner())
    assert app.test_client().get("/").status_code == 401
    client, _, _ = register_user(app)
    response = client.get("/")
    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert 'name="pr_url"' in body
    assert 'name="workspace_name"' in body
    assert 'name="max_llm_calls"' in body
    assert 'name="no_llm"' in body
    assert 'name="csrf_token"' in body
    assert "SUPERSECRET" not in body


@pytest.mark.parametrize(
    "data",
    [
        {"pr_url": ""},
        {"pr_url": "http://github.com/demo/shop/pull/42"},
        {"pr_url": "https://gitlab.com/demo/shop/pull/42"},
        {"pr_url": "https://github.com/demo/shop/issues/42"},
        {"pr_url": "https://github.com/../shop/pull/42"},
        {"pr_url": PR_URL, "workspace_name": "../escape"},
        {"pr_url": PR_URL, "workspace_name": "bad name"},
        {"pr_url": PR_URL, "max_llm_calls": "abc"},
        {"pr_url": PR_URL, "max_llm_calls": "0"},
        {"pr_url": PR_URL, "max_llm_calls": "10001"},
    ],
)
def test_invalid_submission_is_refused_locally(tmp_path, data):
    runner = make_fake_runner()
    app = create_app(settings=_settings(tmp_path), runner=runner)
    client, _, _ = register_user(app)
    response = submit(client, **data)
    assert response.status_code == 400
    body = response.get_data(as_text=True)
    assert 'role="alert"' in body
    assert [job for job in app.extensions["job_registry"].list_jobs()] == []
    assert runner.calls == []
    assert "SUPERSECRET" not in body


def test_valid_submission_returns_immediately_and_runs_in_background(tmp_path):
    runner = make_fake_runner(block=True)
    app = create_app(settings=_settings(tmp_path), runner=runner)
    client, user, _ = register_user(app)
    scoped = f"{SLUG}-u{user['id']}"
    start = time.perf_counter()
    response = submit(
        client, workspace_name="demo-ws", max_llm_calls="7", no_llm="1"
    )
    elapsed = time.perf_counter() - start
    assert response.status_code == 303
    assert elapsed < 2.0
    job_id = job_id_from(response)
    assert job_id.startswith(scoped + "-")
    assert runner.started.wait(timeout=2)

    registry = app.extensions["job_registry"]
    running = registry.get(job_id)
    assert running is not None and running["status"] == "running"
    job_file = tmp_path / "reports" / scoped / "job.json"
    assert job_file.is_file()
    persisted = json.loads(job_file.read_text(encoding="utf-8"))
    for key in (
        "id",
        "status",
        "created_at",
        "finished_at",
        "pr_url",
        "error",
        "report_paths",
        "degraded_agents",
        "llm_calls",
    ):
        assert key in persisted
    assert persisted["pr_url"] == PR_URL

    runner.release.set()
    done = wait_job(registry, job_id)
    assert done["status"] == "done"
    assert done["progress"] == 100
    assert done["degraded_agents"] == ["security"]
    assert done["llm_calls"] == 4
    assert set(done["report_paths"]) == {"dependency", "debt", "security", "synthesis"}

    call = runner.calls[0]
    assert call["pr_url"] == PR_URL
    assert call["workspace_name"] == "demo-ws"
    assert call["max_llm_calls"] == 7
    assert type(call["llm"]).__name__ == "OfflineLLM"
    assert Path(call["output_dir"]).name == scoped

    page = client.get(f"/reviews/{job_id}")
    assert page.status_code == 200
    body = page.get_data(as_text=True)
    assert "done" in body
    assert "security" in body
    assert f"/reviews/{job_id}/download/synthesis" in body
    assert f"/reviews/{job_id}/report" in body

    listing = client.get("/reviews")
    assert listing.status_code == 200
    assert job_id in listing.get_data(as_text=True)


def test_runner_error_is_reported_and_secrets_are_masked(tmp_path):
    secret = "ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
    runner = make_fake_runner(fail_message=f"échec {secret} token=supersecret123")
    app = create_app(settings=_settings(tmp_path), runner=runner)
    client, user, _ = register_user(app)
    scoped = f"{SLUG}-u{user['id']}"
    response = submit(client)
    assert response.status_code == 303
    job_id = job_id_from(response)
    registry = app.extensions["job_registry"]
    job = wait_job(registry, job_id)
    assert job["status"] == "error"
    assert job["error"] is not None
    assert "[REDACTED]" in job["error"]
    assert secret not in job["error"]
    assert "supersecret123" not in job["error"]
    page = client.get(f"/reviews/{job_id}")
    assert page.status_code == 200
    body = page.get_data(as_text=True)
    assert "Erreur" in body
    assert secret not in body
    assert "supersecret123" not in body
    persisted = (tmp_path / "reports" / scoped / "job.json").read_text(encoding="utf-8")
    assert secret not in persisted and "supersecret123" not in persisted


def test_report_display_and_authorized_downloads(tmp_path):
    runner = make_fake_runner()
    app = create_app(settings=_settings(tmp_path), runner=runner)
    client, user, _ = register_user(app)
    scoped = f"{SLUG}-u{user['id']}"
    response = submit(client)
    job_id = job_id_from(response)
    job = wait_job(app.extensions["job_registry"], job_id)
    assert job["status"] == "done"

    report = client.get(f"/reviews/{job_id}/report")
    assert report.status_code == 200
    body = report.get_data(as_text=True)
    assert "changes_required" in body
    assert "high" in body
    assert "Synthèse valide." in body
    assert "SUPERSECRET" not in body

    for name in ("dependency", "debt", "security", "synthesis"):
        download = client.get(f"/reviews/{job_id}/download/{name}")
        assert download.status_code == 200
        assert "attachment" in download.headers.get("Content-Disposition", "")
        assert f"{name}_{scoped}.json" in download.headers.get("Content-Disposition", "")
        payload = json.loads(download.get_data(as_text=True))
        assert isinstance(payload, dict)


def test_report_page_escapes_untrusted_html(tmp_path):
    runner = make_fake_runner()
    app = create_app(settings=_settings(tmp_path), runner=runner)
    client, user, _ = register_user(app)
    scoped = f"{SLUG}-u{user['id']}"
    response = submit(client)
    job_id = job_id_from(response)
    wait_job(app.extensions["job_registry"], job_id)

    synthesis_path = tmp_path / "reports" / scoped / f"synthesis_{scoped}.json"
    payload = json.loads(synthesis_path.read_text(encoding="utf-8"))
    payload["summary"] = "Texte <script>alert(1)</script>"
    synthesis_path.write_text(json.dumps(payload), encoding="utf-8")

    body = client.get(f"/reviews/{job_id}/report").get_data(as_text=True)
    assert "<script>alert(1)</script>" not in body
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in body


def test_refused_downloads_and_path_traversal(tmp_path):
    runner = make_fake_runner()
    app = create_app(settings=_settings(tmp_path), runner=runner)
    client, _, _ = register_user(app)
    response = submit(client)
    job_id = job_id_from(response)
    wait_job(app.extensions["job_registry"], job_id)

    assert client.get(f"/reviews/{job_id}/download/job").status_code == 404
    assert client.get(f"/reviews/{job_id}/download/../job").status_code == 404
    traversal = client.get(f"/reviews/{job_id}/download/..%2F..%2Fjob.json")
    assert traversal.status_code == 404
    assert "job_id" not in traversal.get_data(as_text=True)
    assert client.get(f"/reviews/{job_id}/download/synthesis/../../job.json").status_code == 404
    assert client.get("/reviews/inconnu").status_code == 404
    assert client.get("/reviews/inconnu/report").status_code == 404
    assert client.get("/reviews/inconnu/download/synthesis").status_code == 404


def test_reported_path_outside_job_directory_is_rejected(tmp_path):
    reports_dir = tmp_path / "reports"
    job_dir = reports_dir / "demo_shop_42"
    job_dir.mkdir(parents=True)
    outside = tmp_path / "outside.json"
    outside.write_text('{"secret": "hors dossier"}', encoding="utf-8")
    job = {
        "id": "job-outside",
        "status": "done",
        "created_at": "2026-01-01T00:00:00+00:00",
        "finished_at": "2026-01-01T00:01:00+00:00",
        "pr_url": PR_URL,
        "error": None,
        "report_paths": {"synthesis": str(outside)},
        "degraded_agents": [],
        "llm_calls": 1,
        "slug": "demo_shop_42",
    }
    (job_dir / "job.json").write_text(json.dumps(job), encoding="utf-8")
    app = create_app(settings=_settings(tmp_path), runner=make_fake_runner())
    client, user, _ = register_user(app)
    app.extensions["auth_service"].claim_review("job-outside", user["id"])
    download = client.get("/reviews/job-outside/download/synthesis")
    assert download.status_code == 404
    assert "hors dossier" not in download.get_data(as_text=True)
    report = client.get("/reviews/job-outside/report")
    assert report.status_code == 200
    assert "pas disponible" in report.get_data(as_text=True)


def test_persisted_running_job_is_marked_interrupted_not_done(tmp_path):
    reports_dir = tmp_path / "reports"
    job_dir = reports_dir / "legacy_slug"
    job_dir.mkdir(parents=True)
    saved = {
        "id": "legacy-job",
        "status": "running",
        "created_at": "2026-01-01T00:00:00+00:00",
        "finished_at": None,
        "pr_url": PR_URL,
        "error": None,
        "report_paths": {},
        "degraded_agents": [],
        "llm_calls": 2,
        "slug": "legacy_slug",
    }
    (job_dir / "job.json").write_text(json.dumps(saved), encoding="utf-8")

    app = create_app(settings=_settings(tmp_path), runner=make_fake_runner())
    client, user, _ = register_user(app)
    app.extensions["auth_service"].claim_review("legacy-job", user["id"])
    job = app.extensions["job_registry"].get("legacy-job")
    assert job is not None
    assert job["status"] == "error"
    assert job["status"] != "done"
    assert job["interrupted"] is True
    assert "interrompu" in job["error"].lower()
    assert "reprise" in job["error"].lower()
    persisted = json.loads((job_dir / "job.json").read_text(encoding="utf-8"))
    assert persisted["status"] == "error"
    assert "interrompu" in persisted["error"].lower()
    listing = client.get("/reviews")
    assert listing.status_code == 200
    assert "legacy-job" in listing.get_data(as_text=True)
    page = client.get("/reviews/legacy-job")
    assert page.status_code == 200
    assert "Erreur" in page.get_data(as_text=True)


def test_persisted_done_job_and_reports_are_recovered(tmp_path):
    reports_dir = tmp_path / "reports"
    job_dir = reports_dir / "done_slug"
    paths = _write_reports(str(job_dir))
    saved = {
        "id": "done-job",
        "status": "done",
        "created_at": "2026-01-01T00:00:00+00:00",
        "finished_at": "2026-01-01T00:01:00+00:00",
        "pr_url": PR_URL,
        "error": None,
        "report_paths": paths,
        "degraded_agents": ["debt"],
        "llm_calls": 3,
        "slug": "done_slug",
    }
    (job_dir / "job.json").write_text(json.dumps(saved), encoding="utf-8")

    app = create_app(settings=_settings(tmp_path), runner=make_fake_runner())
    client, user, _ = register_user(app)
    app.extensions["auth_service"].claim_review("done-job", user["id"])
    detail = client.get("/reviews/done-job")
    assert detail.status_code == 200
    assert "done" in detail.get_data(as_text=True)
    download = client.get("/reviews/done-job/download/synthesis")
    assert download.status_code == 200
    assert json.loads(download.get_data(as_text=True))["decision"] == "changes_required"


def test_same_pull_request_cannot_start_twice_while_running(tmp_path):
    runner = make_fake_runner(block=True)
    app = create_app(settings=_settings(tmp_path), runner=runner)
    client, _, _ = register_user(app)
    first = submit(client)
    assert first.status_code == 303
    job_id = job_id_from(first)
    assert runner.started.wait(timeout=2)

    second = submit(client)
    assert second.status_code == 409
    assert "déjà en cours" in second.get_data(as_text=True)
    assert len(app.extensions["job_registry"].list_jobs()) == 1

    runner.release.set()
    wait_job(app.extensions["job_registry"], job_id)


def test_no_llm_flag_and_default_llm_kwargs(tmp_path):
    runner = make_fake_runner()
    app = create_app(settings=_settings(tmp_path), runner=runner)
    client, _, _ = register_user(app)
    response = submit(client, max_llm_calls="12")
    job_id = job_id_from(response)
    wait_job(app.extensions["job_registry"], job_id)
    call = runner.calls[0]
    assert call["llm"] is None
    assert call["max_llm_calls"] == 12
    assert job_id  # le job a bien été exécuté


def test_unknown_job_and_missing_reports_are_graceful(tmp_path):
    runner = make_fake_runner()
    app = create_app(settings=_settings(tmp_path), runner=runner)
    client, user, _ = register_user(app)
    scoped = f"{SLUG}-u{user['id']}"
    response = submit(client)
    job_id = job_id_from(response)
    wait_job(app.extensions["job_registry"], job_id)
    for name in ("dependency", "debt", "security", "synthesis"):
        (tmp_path / "reports" / scoped / f"{name}_{scoped}.json").unlink()
    report = client.get(f"/reviews/{job_id}/report")
    assert report.status_code == 200
    assert "pas disponible" in report.get_data(as_text=True)
    assert client.get(f"/reviews/{job_id}/download/synthesis").status_code == 404
    assert client.get("/reviews/absent").status_code == 404


def test_security_headers_present(tmp_path):
    app = create_app(settings=_settings(tmp_path), runner=make_fake_runner())
    client, _, _ = register_user(app)
    response = client.get("/")
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert "default-src 'self'" in response.headers["Content-Security-Policy"]
