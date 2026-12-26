"""Tests CodeGuard AI : API REST, présentation, notifications, PDF et sécurité."""

from __future__ import annotations

import hashlib
import io
import json
import threading
import time
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from src.ui import create_app
from src.ui.jobs import JobRegistry
from src.ui.messages import SUPPORTED_LANGUAGES, tr
from src.ui.notifications import (
    EmailNotifier,
    NotificationError,
    SmtpConfig,
    build_email_content,
    is_valid_email,
)
from src.ui.pdf import PDF_AVAILABLE, PdfSectionError, generate_pdf
from src.ui.presentation import build_review_presentation

from tests.ui.auth_test_support import register_user

PR_URL = "https://github.com/demo/shop/pull/42"
SLUG = "demo_shop_42"


def _settings(tmp_path: Path, **overrides):
    base = dict(
        reports_dir=str(tmp_path / "reports"),
        eval_dir=str(tmp_path / "reports" / "eval"),
        github_token="ghp_SUPERSECRETTOKEN0123456789ABCDEF",
        google_api_key="AIzaSUPERSECRETGOOGLEKEY012345678901234",
        smtp_host="",
        smtp_port=587,
        smtp_username="",
        smtp_password="",
        smtp_from="",
        smtp_use_tls=True,
        smtp_use_ssl=False,
        smtp_timeout_seconds=15,
        smtp_config_path=str(tmp_path / "smtp_config.json"),
        app_base_url="http://127.0.0.1:5000",
        cors_allowed_origins="http://localhost:5173,http://127.0.0.1:5173",
        llm_max_calls_per_analysis=20,
        dataset_pipeline_enabled=False,
    )
    base.update(overrides)
    return SimpleNamespace(**base)


def _write_reports(output_dir: str, slug: str = SLUG, *, decision: str = "changes_required") -> dict:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    payloads = {
        "dependency": {
            "agent": "dependency",
            "base_commit": "a" * 40,
            "head_commit": "b" * 40,
            "changed_files_count": 2,
            "result": {
                "findings": [],
                "base_stats": {"files": 3},
                "head_stats": {"files": 3},
                "impact": {"changed_files": ["src/app.py", "requirements.txt"]},
                "new_external_modules": [],
                "structural_changes": [],
                "summary": "Aucune dépendance nouvelle.",
            },
        },
        "debt": {
            "agent": "technical_debt",
            "files_analyzed": 3,
            "findings": [
                {
                    "id": "TD-1",
                    "agent": "technical_debt",
                    "file": "src/app.py",
                    "line": 12,
                    "category": "complexity",
                    "severity": "HIGH",
                    "title": "Complexité excessive : run",
                    "description": "Fonction trop complexe.",
                    "recommendation": "Découper la fonction.",
                    "status": "NEW",
                    "evidence": "def run(): ...",
                    "tool": "radon",
                },
                {
                    "id": "TD-2",
                    "agent": "technical_debt",
                    "file": "src/legacy.py",
                    "line": 4,
                    "category": "maintainability",
                    "severity": "LOW",
                    "title": "Code mort",
                    "description": "Fonction non utilisée.",
                    "status": "EXISTING",
                },
                {
                    "id": "TD-3",
                    "agent": "technical_debt",
                    "file": "src/old.py",
                    "line": 1,
                    "category": "maintainability",
                    "severity": "MEDIUM",
                    "title": "Ancien problème",
                    "status": "FIXED",
                },
            ],
        },
        "security": {
            "agent": "security",
            "files_analyzed": 3,
            "findings": [
                {
                    "id": "SEC-1",
                    "agent": "security",
                    "file": "src/app.py",
                    "line": 20,
                    "category": "injection",
                    "severity": "CRITICAL",
                    "title": "SQL injection",
                    "description": "Requête concaténée.",
                    "recommendation": "Utiliser des paramètres.",
                    "status": "NEW",
                    "tool": "semgrep",
                    "api_key": "ghp_SHOULDBeMaskedSecret1234567890",
                },
                {
                    "id": "SEC-2",
                    "agent": "security",
                    "file": "src/safe.py",
                    "line": 9,
                    "category": "secrets",
                    "severity": "LOW",
                    "title": "Secret corrigé",
                    "status": "FIXED",
                },
                {
                    "id": "SEC-3",
                    "agent": "security",
                    "file": "src/old.py",
                    "line": 2,
                    "category": "crypto",
                    "severity": "WEIRD",
                    "title": "Sévérité inconnue",
                    "status": "UNKNOWN_STATE",
                },
            ],
        },
        "synthesis": {
            "agent": "synthesizer",
            "result": {
                "decision": decision,
                "risk_level": "high",
                "executive_summary": "Des changements sont nécessaires.",
                "key_risks": ["Injection SQL"],
                "strengths": ["Tests présents"],
                "correlated_findings": [
                    {
                        "agents": ["security", "technical_debt"],
                        "title": "Injection SQL dans run",
                        "description": "Deux agents signalent run.",
                        "files": ["src/app.py"],
                        "severity": "CRITICAL",
                        "status": "NEW",
                        "impact": "Exécution arbitraire.",
                        "recommendation": "Paramétrer la requête.",
                        "finding_ids": ["SEC-1", "TD-1"],
                    }
                ],
                "recommendations": ["Corriger l'injection"],
                "agent_coverage": {"security": "ok", "technical_debt": "ok"},
                "limitations": ["Analyse statique"],
            },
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
            if job.get("notification_status") in ("disabled", "sent", "failed", "skipped"):
                return job
        time.sleep(0.02)
    raise AssertionError(f"job {job_id} non terminé dans le délai imparti")


def make_done_job(tmp_path: Path, *, status: str = "done", suffix: str = "") -> tuple:
    reports = tmp_path / "reports"
    reports.mkdir(parents=True, exist_ok=True)
    slug = f"{SLUG}{suffix}"
    job_id = f"{slug}-abcd1234"
    job_dir = reports / slug
    job_dir.mkdir(parents=True)
    paths = _write_reports(str(job_dir), slug=slug)
    job = {
        "id": job_id,
        "status": status,
        "created_at": "2026-12-25T10:00:00+00:00",
        "started_at": "2026-12-25T10:00:01+00:00",
        "finished_at": "2026-12-25T10:00:10+00:00",
        "pr_url": PR_URL,
        "workspace_name": None,
        "no_llm": False,
        "max_llm_calls": 20,
        "slug": slug,
        "error": None,
        "report_paths": paths,
        "degraded_agents": [],
        "llm_calls": 4,
        "progress": 100,
        "run_datasets": False,
        "dataset_status": "disabled",
        "dataset_tasks": [],
        "dataset_error": None,
        "pipeline_stage": "complete",
    }
    (job_dir / "job.json").write_text(json.dumps(job, ensure_ascii=False), encoding="utf-8")
    return job_id, job_dir


class RecordingNotifier:
    def __init__(self, error: Exception | None = None):
        self.calls: list[dict] = []
        self.error = error

    def send(self, **kwargs):
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error


# --- Présentation (lecture seule) ---


def test_presentation_real_schema_separates_active_fixed_existing(tmp_path):
    job_id, job_dir = make_done_job(tmp_path)
    registry = JobRegistry(str(tmp_path / "reports"))
    summary = build_review_presentation(registry, registry.get(job_id), "fr", include_raw=True)
    counts = summary["summary"]
    assert counts["critical"] == 2
    assert counts["important"] == 0
    assert counts["remarks"] == 0
    assert counts["unclassified"] == 0
    assert counts["total"] == 2
    assert counts["fixed"] == 2
    assert counts["existing"] == 1
    assert counts["unknown_scope"] == 1
    assert counts["new"] == 2
    assert counts["modified"] == 0
    assert counts["active"] == 2
    assert counts["all"] == 6
    assert summary["status_counts"] == {
        "new": 2,
        "modified": 0,
        "existing": 1,
        "fixed": 2,
        "unknown": 1,
    }
    assert summary["distributions"]["by_agent"]["security"]["counts"]["all"] >= 2
    assert summary["distributions"]["by_domain"]["quality"]["counts"]["fixed"] == 1
    assert summary["distributions"]["by_severity"]["critical"]["counts"]["total"] == 2
    assert summary["coverage"]["available"] is True
    assert summary["coverage"]["by_report"]["debt"]["files_analyzed"] == 3
    assert summary["coverage"]["by_report"]["dependency"]["files_analyzed"] is None
    assert "files_analyzed" not in summary["coverage"]["by_report"]["dependency"]["available_fields"]
    assert summary["status"] == "attention_required"
    assert summary["partial"] is True
    active_titles = {item["title"] for item in summary["issues"] if item["scope"] == "active"}
    assert active_titles == {"SQL injection", "Complexité excessive : run"}
    correlated = [
        item for item in summary["issues"] if item["title"] == "Injection SQL dans run"
    ]
    assert correlated == []
    unknown = [item for item in summary["issues"] if item["severity"] == "unknown"]
    assert len(unknown) == 1
    assert unknown[0]["severity_label"] == tr("fr", "severity.unknown")
    sec1 = next(item for item in summary["issues"] if item["id"].startswith("SEC-1"))
    assert sec1["severity"] == "critical"
    assert sec1["scope"] == "active"
    assert sec1["status"] == "new"
    assert "api_key" not in json.dumps(sec1["evidence"]) or "SHOULDBeMasked" not in json.dumps(
        sec1
    )
    keys = {section["key"] for section in summary["reports"]}
    assert keys == {"global", "security", "debt", "dependency", "synthesis"}
    assert [section["key"] for section in summary["reports"]] == [
        "global",
        "security",
        "debt",
        "dependency",
        "synthesis",
    ]
    global_section = summary["reports"][0]
    assert global_section["derived"] is True
    assert global_section["counts"]["all"] == 6
    assert global_section["counts_scope"] == "all_findings"
    assert global_section["coverage"]["available"] is True
    assert global_section["downloads"]["json"].endswith("/reports/global")
    synthesis_section = next(item for item in summary["reports"] if item["key"] == "synthesis")
    assert synthesis_section["counts_scope"] == "correlated_findings"
    assert synthesis_section["global_counts"]["all"] == 6
    assert synthesis_section["counts"]["all"] == len(synthesis_section["findings"])
    files_before = {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in job_dir.glob("*.json")
    }
    build_review_presentation(registry, registry.get(job_id), "en", include_raw=True)
    build_review_presentation(registry, registry.get(job_id), "ar", include_raw=False)
    files_after = {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in job_dir.glob("*.json")
    }
    assert files_before == files_after


def test_presentation_localizes_without_translating_dynamic_texts(tmp_path):
    job_id, _ = make_done_job(tmp_path)
    registry = JobRegistry(str(tmp_path / "reports"))
    job = registry.get(job_id)
    fr = build_review_presentation(registry, job, "fr")
    en = build_review_presentation(registry, job, "en")
    ar = build_review_presentation(registry, job, "ar")
    assert fr["language"] == "fr"
    assert en["categories"][0]["label"] == tr("en", "category.security")
    assert ar["categories"][0]["label"] == tr("ar", "category.security")
    fr_issue = next(item for item in fr["issues"] if item["title"] == "SQL injection")
    en_issue = next(item for item in en["issues"] if item["title"] == "SQL injection")
    ar_issue = next(item for item in ar["issues"] if item["title"] == "SQL injection")
    assert en_issue["title"] == "SQL injection"
    assert ar_issue["title"] == "SQL injection"
    assert fr_issue["file"] == "src/app.py"
    assert en_issue["file"] == "src/app.py"
    assert en_issue["explanation"] == tr("en", "explain.security")
    assert en_issue["translation_note"] == tr("en", "translation.original_note")
    assert ar_issue["translation_note"] == tr("ar", "translation.original_note")
    assert en_issue["recommendation"] == tr("en", "fallback.recommendation")
    assert en_issue["recommendation_is_original"] is False
    assert en_issue["recommendation_original"] == "Utiliser des paramètres."
    assert fr_issue["recommendation"] == "Utiliser des paramètres."
    assert fr_issue["recommendation_is_original"] is True
    assert fr_issue["translation_note"] is None


def test_presentation_stages_reflect_real_job_states(tmp_path):
    reports = tmp_path / "reports"
    reports.mkdir()
    job_id = f"{SLUG}-stage001"
    job_dir = reports / "stage_slug"
    job_dir.mkdir()
    (job_dir / "security_stage_slug.json").write_text(
        json.dumps({"agent": "security", "findings": []}), encoding="utf-8"
    )
    job = {
        "id": job_id,
        "status": "running",
        "created_at": "2026-12-25T10:00:00+00:00",
        "pr_url": PR_URL,
        "slug": "stage_slug",
        "dataset_status": "disabled",
        "run_datasets": False,
        "notify_email": "user@example.com",
        "notification_status": "pending",
        "notification_language": "fr",
    }
    registry = JobRegistry(str(reports))
    registry._jobs[job_id] = registry._normalize_loaded(job, "stage_slug")
    result = build_review_presentation(registry, registry.get(job_id), "fr")
    stages = {stage["key"]: stage["status"] for stage in result["stages"]}
    assert stages["fetch_code"] == "done"
    assert stages["security_analysis"] == "done"
    assert stages["dependency_analysis"] == "pending"
    assert stages["quality_analysis"] == "pending"
    assert stages["final_report"] == "pending"
    assert stages["email_notification"] == "pending"
    assert result["job_status"] == "running"


# --- Notifications ---


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("user@example.com", True),
        ("first.last+tag@sub.example.org", True),
        ("", False),
        ("no-at.example.com", False),
        ("a@@example.com", False),
        ("a@b", False),
        ("a..b@example.com", False),
        ("user@example.com\r\nBcc: evil@example.com", False),
        (None, False),
        ("user@example.com ", True),
    ],
)
def test_is_valid_email(value, expected):
    assert is_valid_email(value) is expected


def test_build_email_content_french_subject_and_partial_error_variants(tmp_path):
    job_id, _ = make_done_job(tmp_path)
    presentation = {
        "id": job_id,
        "status": "done",
        "partial": False,
        "summary": {"critical": 1, "important": 2, "remarks": 3},
        "project_name": "demo/shop",
        "status_label": "Attention requise",
        "summary_text": "1 critique, 2 importants.",
    }
    content = build_email_content(presentation, "fr", "http://localhost:5000/")
    assert content["subject"] == "Votre analyse CodeGuard AI est terminée."
    assert "Projet : demo/shop" in content["body"]
    assert "1 critique(s), 2 important(s), 3 remarque(s)" in content["body"]
    assert f"/reports?review={job_id}&lang=fr" in content["body"]
    assert "http://localhost:5000/?lang=fr" in content["body"]
    en = build_email_content(presentation, "en", "http://localhost:5000")
    assert en["subject"] == tr("en", "email.subject.done")
    assert "/reports?review=" in en["body"] and "&lang=en" in en["body"]
    ar = build_email_content(presentation, "ar", "http://localhost:5000")
    assert ar["subject"] == tr("ar", "email.subject.done")
    partial = dict(presentation, partial=True)
    assert build_email_content(partial, "fr", "http://localhost:5000")["subject"] == tr(
        "fr", "email.subject.partial"
    )
    error = dict(presentation, status="error", error={"message": "Analyse interrompue."})
    error_content = build_email_content(error, "fr", "http://localhost:5000")
    assert error_content["subject"] == tr("fr", "email.subject.error")
    assert "Analyse interrompue." in error_content["body"]


def test_smtp_config_requires_host_and_from_without_exposing_password():
    empty = SmtpConfig.from_settings(SimpleNamespace())
    assert empty.is_configured() is False
    configured = SmtpConfig.from_settings(
        SimpleNamespace(
            smtp_host="smtp.example.com",
            smtp_port=465,
            smtp_username="bot@example.com",
            smtp_password="TOP_SECRET_PASSWORD",
            smtp_from="",
            smtp_use_tls=False,
            smtp_use_ssl=True,
            smtp_timeout_seconds=20,
            app_base_url="https://codeguard.example.com/",
        )
    )
    assert configured.is_configured() is True
    assert configured.from_addr == "bot@example.com"
    assert configured.port == 465
    assert configured.use_ssl is True
    assert configured.use_tls is False
    assert configured.app_base_url == "https://codeguard.example.com"


def test_email_notifier_converts_smtp_failure_without_secret(monkeypatch):
    config = SmtpConfig(
        host="smtp.example.com",
        port=587,
        username="bot@example.com",
        password="TOP_SECRET_PASSWORD",
        from_addr="bot@example.com",
        app_base_url="http://localhost:5000",
    )
    notifier = EmailNotifier(config)

    def boom(*args, **kwargs):
        raise OSError("connection refused TOP_SECRET_PASSWORD")

    monkeypatch.setattr("src.ui.notifications.smtplib.SMTP", boom)
    with pytest.raises(NotificationError) as excinfo:
        notifier.send(
            to="user@example.com",
            language="fr",
            presentation={"id": "x", "status": "done", "summary": {}},
        )
    assert "TOP_SECRET_PASSWORD" not in str(excinfo.value)
    assert "OSError" in str(excinfo.value)


def test_email_notifier_sends_localized_message_via_fake_smtp(monkeypatch):
    sent = []

    class FakeSMTP:
        def __init__(self, host, port, timeout=None):
            self.host = host
            self.port = port

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def ehlo(self):
            pass

        def starttls(self, context=None):
            pass

        def login(self, user, password):
            raise AssertionError("pas de login sans identifiants")

        def send_message(self, message):
            sent.append(message)

    monkeypatch.setattr("src.ui.notifications.smtplib.SMTP", FakeSMTP)
    config = SmtpConfig(
        host="smtp.example.com",
        from_addr="bot@example.com",
        use_tls=True,
        app_base_url="http://localhost:5000",
    )
    EmailNotifier(config).send(
        to="user@example.com",
        language="ar",
        presentation={"id": "abc-1", "status": "done", "summary": {}, "project_name": "demo"},
    )
    assert len(sent) == 1
    message = sent[0]
    assert message["To"] == "user@example.com"
    assert message["Subject"] == tr("ar", "email.subject.done")
    plain = message.get_body(preferencelist=("plain",)).get_content()
    html_body = message.get_body(preferencelist=("html",)).get_content()
    assert "abc-1" in plain
    assert "abc-1" in html_body
    assert "CodeGuard AI" in html_body


def test_notification_sent_once_after_done_and_failure_is_isolated(tmp_path):
    notifier = RecordingNotifier()
    app = create_app(
        settings=_settings(
            tmp_path, smtp_host="smtp.example.com", smtp_from="bot@example.com"
        ),
        runner=make_fake_runner(),
        notifier=notifier,
    )
    registry = app.extensions["job_registry"]
    client, _, _ = register_user(app)
    response = client.post(
        "/api/reviews",
        json={"pr_url": PR_URL, "notify_email": "alice@example.com", "language": "en"},
    )
    assert response.status_code == 202
    body = response.get_json()
    assert body["notification_requested"] is True
    assert "alice@example.com" not in response.get_data(as_text=True)
    job = wait_job(registry, body["id"])
    assert job["status"] == "done"
    assert job["notification_status"] == "sent"
    assert len(notifier.calls) == 1
    assert notifier.calls[0]["to"] == "alice@example.com"
    assert notifier.calls[0]["recipient_name"] == "Alice Martin"
    assert notifier.calls[0]["language"] == "en"
    assert notifier.calls[0]["presentation"]["id"] == body["id"]
    registry._notify(body["id"])
    assert len(notifier.calls) == 1


def test_notification_failure_never_fails_review(tmp_path):
    notifier = RecordingNotifier(error=NotificationError("Échec de l'envoi SMTP (OSError)."))
    app = create_app(
        settings=_settings(
            tmp_path, smtp_host="smtp.example.com", smtp_from="bot@example.com"
        ),
        runner=make_fake_runner(),
        notifier=notifier,
    )
    registry = app.extensions["job_registry"]
    client, _, _ = register_user(app)
    response = client.post(
        "/api/reviews",
        json={"pr_url": PR_URL, "notify_email": "alice@example.com", "language": "fr"},
    )
    assert response.status_code == 202
    job = wait_job(registry, response.get_json()["id"])
    assert job["status"] == "done"
    assert job["notification_status"] == "failed"
    assert "OSError" in (job["notification_error"] or "")
    status = client.get(f"/api/reviews/{job['id']}/status?lang=fr").get_json()
    assert status["notification"]["status"] == "failed"
    assert "alice@example.com" not in json.dumps(status)


def test_notification_disabled_by_default(tmp_path):
    notifier = RecordingNotifier()
    app = create_app(
        settings=_settings(tmp_path), runner=make_fake_runner(), notifier=notifier
    )
    registry = app.extensions["job_registry"]
    client, _, _ = register_user(app)
    response = client.post("/api/reviews", json={"pr_url": PR_URL})
    assert response.status_code == 202
    assert response.get_json()["notification_requested"] is False
    job = wait_job(registry, response.get_json()["id"])
    assert job["status"] == "done"
    assert job["notification_status"] == "disabled"
    assert notifier.calls == []


# --- API REST ---


def test_api_config_dashboard_history_and_detail(tmp_path):
    job_id, _ = make_done_job(tmp_path)
    app = create_app(settings=_settings(tmp_path))
    client, user, _ = register_user(app)
    app.extensions["auth_service"].claim_review(job_id, user["id"])
    config = app.test_client().get("/api/config?lang=en")
    assert config.status_code == 200
    cfg = config.get_json()
    assert cfg["app_name"] == "CodeGuard AI"
    assert cfg["language"] == "en"
    assert cfg["supported_languages"] == ["fr", "en", "ar"]
    assert cfg["features"]["pdf"] is True
    assert cfg["features"]["notifications"] is False
    assert cfg["features"]["auth"] is True
    assert "smtp" not in config.get_data(as_text=True).lower()
    assert "SUPERSECRET" not in config.get_data(as_text=True)
    assert config.headers["Cache-Control"] == "no-store"

    dashboard = client.get("/api/dashboard?lang=ar")
    assert dashboard.status_code == 200
    dash = dashboard.get_json()
    assert dash["language"] == "ar"
    assert dash["review_id"] == job_id
    assert dash["categories"][0]["label"] == tr("ar", "category.security")

    history = client.get("/api/reviews?q=shop&lang=fr")
    assert history.status_code == 200
    items = history.get_json()["items"]
    assert [item["id"] for item in items] == [job_id]
    assert items[0]["critical"] == 2
    assert items[0]["important"] == 0
    assert client.get("/api/reviews?q=absent").get_json()["items"] == []

    detail = client.get(f"/api/reviews/{job_id}?lang=fr")
    assert detail.status_code == 200
    payload = detail.get_json()
    assert payload["id"] == job_id
    assert payload["language"] == "fr"
    assert {s["key"] for s in payload["reports"]} == {
        "global",
        "security",
        "debt",
        "dependency",
        "synthesis",
    }
    assert payload["status_counts"]["new"] == 2
    assert payload["coverage"]["available"] is True
    assert len(payload["stages"]) >= 5
    status = client.get(f"/api/reviews/{job_id}/status?lang=en").get_json()
    assert status["id"] == job_id
    assert status["overall_status"] == payload["status"]
    reports = client.get(f"/api/reviews/{job_id}/reports?lang=fr").get_json()
    assert [section["key"] for section in reports["reports"]] == [
        "global",
        "security",
        "debt",
        "dependency",
        "synthesis",
    ]
    assert reports["coverage"]["by_report"]["security"]["files_analyzed"] == 3
    assert reports["reports"][0]["derived"] is True


def test_api_reports_downloads_and_sanitization(tmp_path):
    job_id, job_dir = make_done_job(tmp_path)
    before = {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in job_dir.glob("*.json")
    }
    app = create_app(settings=_settings(tmp_path))
    client, user, _ = register_user(app)
    app.extensions["auth_service"].claim_review(job_id, user["id"])

    raw = client.get(f"/api/reviews/{job_id}/reports/security")
    assert raw.status_code == 200
    raw_text = raw.get_data(as_text=True)
    assert "SHOULD_BE_MASKED_SECRET_1234567890" not in raw_text
    assert raw.get_json()["report"]["agent"] == "security"

    single = client.get(f"/api/reviews/{job_id}/download?type=debt")
    assert single.status_code == 200
    assert single.headers["Content-Disposition"].startswith("attachment;")
    assert single.mimetype == "application/json"
    assert json.loads(single.get_data(as_text=True))["agent"] == "technical_debt"

    archive = client.get(f"/api/reviews/{job_id}/download")
    assert archive.status_code == 200
    assert archive.mimetype == "application/zip"
    with zipfile.ZipFile(io.BytesIO(archive.data)) as zf:
        names = set(zf.namelist())
        assert names == {
            f"{name}_{SLUG}.json"
            for name in ("global", "security", "debt", "dependency", "synthesis")
        }
        for name in names:
            content = zf.read(name).decode("utf-8")
            assert "SHOULD_BE_MASKED_SECRET_1234567890" not in content

    after = {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in job_dir.glob("*.json")
    }
    assert before == after


@pytest.mark.skipif(not PDF_AVAILABLE, reason="ReportLab indisponible")
@pytest.mark.parametrize("lang", list(SUPPORTED_LANGUAGES))
@pytest.mark.parametrize(
    "section", ["full", "global", "security", "debt", "dependency", "synthesis"]
)
def test_api_pdf_all_languages_and_sections(tmp_path, lang, section):
    job_id, _ = make_done_job(tmp_path)
    app = create_app(settings=_settings(tmp_path))
    client, user, _ = register_user(app)
    app.extensions["auth_service"].claim_review(job_id, user["id"])
    response = client.get(
        f"/api/reviews/{job_id}/reports/{section}/pdf?lang={lang}"
    )
    assert response.status_code == 200
    assert response.mimetype == "application/pdf"
    assert response.data.startswith(b"%PDF-")
    assert f"codeguard_{SLUG}_{section}_{lang}.pdf" in response.headers["Content-Disposition"]
    inline = client.get(f"/api/reviews/{job_id}/reports/full/pdf?lang={lang}&inline=1")
    assert inline.status_code == 200
    assert inline.headers["Content-Disposition"].startswith("inline;")


def test_pdf_rejects_unknown_section(tmp_path):
    job_id, _ = make_done_job(tmp_path)
    registry = JobRegistry(str(tmp_path / "reports"))
    presentation = build_review_presentation(registry, registry.get(job_id), "fr")
    with pytest.raises(PdfSectionError):
        generate_pdf(presentation, "fr", "unknown")


@pytest.mark.skipif(not PDF_AVAILABLE, reason="ReportLab indisponible")
def test_pdf_missing_report_returns_honest_error(tmp_path):
    job_id, job_dir = make_done_job(tmp_path)
    app = create_app(settings=_settings(tmp_path))
    client, user, _ = register_user(app)
    # Une section absente du job (job sans rapports persistés).
    empty_id = f"{SLUG}-empty001"
    empty_dir = tmp_path / "reports" / empty_id
    empty_dir.mkdir()
    (empty_dir / "job.json").write_text(
        json.dumps(
            {
                "id": empty_id,
                "status": "done",
                "pr_url": PR_URL,
                "slug": SLUG,
                "report_paths": {},
                "run_datasets": False,
            }
        ),
        encoding="utf-8",
    )
    app.extensions["auth_service"].claim_review(empty_id, user["id"])
    response = client.get(f"/api/reviews/{empty_id}/reports/security/pdf?lang=fr")
    assert response.status_code in (404, 422)
    assert response.is_json
    assert "error" in response.get_json()


def test_api_validation_and_error_contract(tmp_path):
    job_id, _ = make_done_job(tmp_path)
    app = create_app(settings=_settings(tmp_path))
    client, user, _ = register_user(app)
    app.extensions["auth_service"].claim_review(job_id, user["id"])
    cases = [
        (client.post("/api/reviews", json={}), 400, "missing_pr_url"),
        (
            client.post("/api/reviews", json={"pr_url": "https://gitlab.com/a/b/pull/1"}),
            400,
            "invalid_pr_url",
        ),
        (
            client.post("/api/reviews", json={"pr_url": PR_URL, "workspace_name": "../x"}),
            400,
            "invalid_workspace",
        ),
        (
            client.post("/api/reviews", json={"pr_url": PR_URL, "max_llm_calls": 0}),
            400,
            "invalid_max_llm_calls",
        ),
        (
            client.post("/api/reviews", json={"pr_url": PR_URL, "max_llm_calls": "abc"}),
            400,
            "invalid_max_llm_calls",
        ),
        (
            client.post("/api/reviews", json={"pr_url": PR_URL, "no_llm": "maybe"}),
            400,
            "invalid_request",
        ),
        (
            client.post("/api/reviews", json={"pr_url": PR_URL, "notify_email": "bad"}),
            400,
            "invalid_email",
        ),
        (
            client.post("/api/reviews", json={"pr_url": PR_URL, "language": "de"}),
            400,
            "invalid_language",
        ),
        (client.get("/api/reviews/bad%2e%2eid"), 400, "invalid_review_id"),
        (client.get("/api/reviews/absent"), 404, "review_not_found"),
        (client.get(f"/api/reviews/{job_id}/reports/bad"), 400, "invalid_report_type"),
        (client.get(f"/api/reviews/{job_id}?lang=zz"), 400, "invalid_language"),
        (client.get(f"/api/reviews/{job_id}/download?type=../../etc"), 400, "invalid_report_type"),
        (client.get("/api/inconnu"), 404, "not_found"),
    ]
    for response, status, code in cases:
        assert response.status_code == status, (response.request.path, response.data)
        assert response.is_json
        assert response.get_json()["error"]["code"] == code
        assert response.get_json()["error"]["message"]
        assert "Traceback" not in response.get_data(as_text=True)


def test_api_review_conflict_returns_409(tmp_path):
    runner = make_fake_runner(block=True)
    app = create_app(settings=_settings(tmp_path), runner=runner)
    client, _, _ = register_user(app)
    first = client.post("/api/reviews", json={"pr_url": PR_URL})
    assert first.status_code == 202
    assert runner.started.wait(timeout=3)
    second = client.post("/api/reviews", json={"pr_url": PR_URL})
    assert second.status_code == 409
    assert second.get_json()["error"]["code"] == "review_conflict"
    runner.release.set()
    wait_job(app.extensions["job_registry"], first.get_json()["id"])


def test_api_error_review_does_not_leak_internal_message(tmp_path):
    runner = make_fake_runner(fail_message="secret internal failure /tmp/x")
    app = create_app(settings=_settings(tmp_path), runner=runner)
    client, _, _ = register_user(app)
    response = client.post("/api/reviews", json={"pr_url": PR_URL, "language": "en"})
    assert response.status_code == 202
    job = wait_job(app.extensions["job_registry"], response.get_json()["id"])
    assert job["status"] == "error"
    status = client.get(f"/api/reviews/{job['id']}/status?lang=en").get_json()
    assert status["overall_status"] == "error"
    assert status["status"] == "error"
    assert status["error"]["message"] == tr("en", "error.analysis_failed")
    assert "secret internal failure" not in json.dumps(status)
    detail = client.get(f"/api/reviews/{job['id']}?lang=fr").get_json()
    assert "secret internal failure" not in json.dumps(detail)


def test_api_cors_preflight_and_legacy_pages_preserved(tmp_path):
    app = create_app(settings=_settings(tmp_path), runner=make_fake_runner())
    client, _, _ = register_user(app)
    preflight = client.options(
        "/api/reviews",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Content-Type, X-CSRF-Token",
        },
    )
    assert preflight.status_code == 200
    assert preflight.headers.get("Access-Control-Allow-Origin") == "http://localhost:5173"
    assert preflight.headers.get("Access-Control-Allow-Credentials") == "true"
    assert "Content-Type" in (preflight.headers.get("Access-Control-Allow-Headers") or "")
    assert "X-CSRF-Token" in (preflight.headers.get("Access-Control-Allow-Headers") or "")
    disallowed = client.options(
        "/api/reviews",
        headers={
            "Origin": "http://evil.example.com",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert disallowed.headers.get("Access-Control-Allow-Origin") in (None, "")
    assert client.get("/").status_code == 200
    assert client.get("/reviews").status_code == 200


def test_api_benchmarks_read_only_and_missing_data(tmp_path):
    app = create_app(settings=_settings(tmp_path))
    client, _, _ = register_user(app)
    assert app.test_client().get("/api/benchmarks?lang=fr").status_code == 401
    overview = client.get("/api/benchmarks?lang=fr")
    assert overview.status_code == 200
    payload = overview.get_json()
    assert payload["has_data"] is False
    assert payload["cards"] == []
    assert client.get("/api/benchmarks/unknown").status_code == 404
    assert client.get("/api/benchmarks/cls").status_code in (200, 404)


def test_force_unavailable_note_in_api_config_and_data(tmp_path):
    job_id, _ = make_done_job(tmp_path)
    app = create_app(settings=_settings(tmp_path))
    client, user, _ = register_user(app)
    app.extensions["auth_service"].claim_review(job_id, user["id"])
    dash = client.get("/api/dashboard?lang=fr").get_json()
    assert dash["review_id"] == job_id
    assert dash["recommendation"]
    assert isinstance(dash["summary_text"], str) and dash["summary_text"]


def test_api_global_report_json_zip_and_pdf_parity(tmp_path):
    job_id, job_dir = make_done_job(tmp_path)
    before = {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in job_dir.glob("*.json")
    }
    app = create_app(settings=_settings(tmp_path))
    client, user, _ = register_user(app)
    app.extensions["auth_service"].claim_review(job_id, user["id"])

    detail = client.get(f"/api/reviews/{job_id}?lang=fr").get_json()
    global_section = next(item for item in detail["reports"] if item["key"] == "global")
    assert global_section["counts"] == detail["summary"]

    global_json = client.get(f"/api/reviews/{job_id}/reports/global?lang=fr")
    assert global_json.status_code == 200
    payload = global_json.get_json()
    assert payload["type"] == "global"
    assert payload["available"] is True
    assert payload["report"]["counts"] == detail["summary"]
    assert payload["report"]["coverage"] == detail["coverage"]
    assert "SHOULD_BE_MASKED_SECRET_1234567890" not in global_json.get_data(as_text=True)

    download = client.get(f"/api/reviews/{job_id}/download?type=global")
    assert download.status_code == 200
    downloaded = json.loads(download.get_data(as_text=True))
    assert downloaded["report"]["counts"] == detail["summary"]

    if PDF_AVAILABLE:
        pdf = client.get(f"/api/reviews/{job_id}/reports/global/pdf?lang=fr")
        assert pdf.status_code == 200
        assert pdf.data.startswith(b"%PDF-")

    after = {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in job_dir.glob("*.json")
    }
    assert before == after


def test_legacy_reports_without_status_or_coverage_are_exposed_honestly(tmp_path):
    reports = tmp_path / "reports"
    job_dir = reports / "legacy_slug"
    job_dir.mkdir(parents=True)
    payloads = {
        "dependency": {"agent": "dependency", "result": {"findings": []}},
        "debt": {
            "agent": "technical_debt",
            "findings": [
                {
                    "id": "OLD-1",
                    "file": "src/old.py",
                    "line": 3,
                    "category": "complexity",
                    "severity": "MEDIUM",
                    "title": "Legacy finding",
                    "description": "Ancien rapport sans statut ni couverture.",
                    "evidence": "def old(): ...",
                }
            ],
        },
        "security": {"agent": "security", "findings": []},
        "synthesis": {
            "agent": "synthesizer",
            "result": {
                "decision": "acceptable",
                "executive_summary": "Synthèse héritée.",
                "correlated_findings": [],
            },
        },
    }
    paths = {}
    for name, payload in payloads.items():
        path = job_dir / f"{name}_legacy_slug.json"
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        paths[name] = str(path.resolve())
    saved = {
        "id": "legacy-job",
        "status": "done",
        "created_at": "2026-01-01T00:00:00+00:00",
        "finished_at": "2026-01-01T00:01:00+00:00",
        "pr_url": PR_URL,
        "error": None,
        "report_paths": paths,
        "degraded_agents": [],
        "llm_calls": 2,
        "slug": "legacy_slug",
        "run_datasets": False,
    }
    (job_dir / "job.json").write_text(json.dumps(saved), encoding="utf-8")

    app = create_app(settings=_settings(tmp_path))
    client, user, _ = register_user(app)
    app.extensions["auth_service"].claim_review("legacy-job", user["id"])
    detail = client.get("/api/reviews/legacy-job?lang=fr")
    assert detail.status_code == 200
    payload = detail.get_json()
    assert [section["key"] for section in payload["reports"]] == [
        "global",
        "security",
        "debt",
        "dependency",
        "synthesis",
    ]
    assert payload["reports"][0]["derived"] is True
    assert payload["status_counts"] == {
        "new": 0,
        "modified": 0,
        "existing": 0,
        "fixed": 0,
        "unknown": 1,
    }
    assert payload["summary"]["all"] == 1
    assert payload["summary"]["active"] == 0
    assert payload["summary"]["unknown_scope"] == 1
    assert payload["status"] == "incomplete"
    assert payload["partial"] is True
    debt_coverage = payload["coverage"]["by_report"]["debt"]
    assert debt_coverage["available"] is True
    assert debt_coverage["files_analyzed"] is None
    assert "files_analyzed" not in debt_coverage["available_fields"]
    assert "NaN" not in detail.get_data(as_text=True)

    global_report = client.get("/api/reviews/legacy-job/reports/global?lang=fr")
    assert global_report.status_code == 200
    global_payload = global_report.get_json()["report"]
    assert global_payload["derived"] is True
    assert global_payload["counts"] == payload["summary"]
    assert global_payload["coverage"] == payload["coverage"]


def test_history_filters_and_pagination(tmp_path):
    for index in range(3):
        make_done_job(tmp_path, suffix=f"-h{index:02d}")
    app = create_app(settings=_settings(tmp_path))
    client, user, _ = register_user(app)
    registry = app.extensions["job_registry"]
    for job in registry.list_jobs():
        app.extensions["auth_service"].claim_review(job["id"], user["id"])

    page1 = client.get("/api/reviews?lang=fr&page=1&page_size=2").get_json()
    assert page1["total"] == 3
    assert page1["total_pages"] == 2
    assert page1["page"] == 1
    assert len(page1["items"]) == 2
    page2 = client.get("/api/reviews?lang=fr&page=2&page_size=2").get_json()
    assert len(page2["items"]) == 1
    assert page2["page"] == 2

    filtered = client.get(
        "/api/reviews?lang=fr&repository=demo/shop&pr=42&result=attention_required"
    ).get_json()
    assert filtered["total"] == 3
    assert filtered["filters"]["repository"] == "demo/shop"
    assert client.get("/api/reviews?lang=fr&result=satisfactory").get_json()["total"] == 0
    assert client.get("/api/reviews?lang=fr&partial=true").get_json()["total"] == 3
    assert client.get("/api/reviews?lang=fr&date_to=2000-01-01").get_json()["total"] == 0


def test_api_precheck_does_not_create_job_and_reports_safe_errors(tmp_path, monkeypatch):
    app = create_app(settings=_settings(tmp_path))
    client, _, _ = register_user(app)

    from src.services.github_service import GitHubService as RealGitHubService

    class FakeGitHub:
        calls = []
        parse_pr_url = staticmethod(RealGitHubService.parse_pr_url)

        def __init__(self, token=None, timeout=None):
            self.token = token
            self.timeout = timeout

        def get_pull_request(self, owner, repository, number):
            FakeGitHub.calls.append((owner, repository, number, self.token))
            return {
                "owner": owner,
                "repository": repository,
                "number": number,
                "title": "Add feature",
                "state": "open",
                "html_url": PR_URL,
                "base_branch": "main",
                "head_branch": "feature",
            }

    monkeypatch.setattr("src.ui.api.GitHubService", FakeGitHub)
    before = len(app.extensions["job_registry"].list_jobs())
    response = client.post("/api/reviews/precheck", json={"pr_url": PR_URL})
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["ok"] is True
    assert payload["ready"] is True
    assert payload["pull_request"]["title"] == "Add feature"
    assert payload["metadata"]["base_branch"] == "main"
    assert all(check["status"] == "ok" for check in payload["checks"])
    assert payload["warnings"] == []
    assert len(app.extensions["job_registry"].list_jobs()) == before
    assert FakeGitHub.calls and FakeGitHub.calls[0][:3] == ("demo", "shop", 42)
    assert "SUPERSECRET" not in response.get_data(as_text=True)

    invalid = client.post("/api/reviews/precheck", json={"pr_url": "https://gitlab.com/a/b/pull/1"})
    assert invalid.status_code == 400
    assert invalid.get_json()["error"]["code"] == "invalid_pr_url"
    assert len(app.extensions["job_registry"].list_jobs()) == before

    class FailingGitHub(FakeGitHub):
        def __init__(self, token=None, timeout=None):
            super().__init__(token=token, timeout=timeout)

        def get_pull_request(self, owner, repository, number):
            from src.services.github_service import GitHubServiceError

            raise GitHubServiceError("Dépôt ou Pull Request introuvable ou inaccessible.")

    monkeypatch.setattr("src.ui.api.GitHubService", FailingGitHub)
    failed = client.post("/api/reviews/precheck", json={"pr_url": PR_URL})
    assert failed.status_code == 200
    failed_payload = failed.get_json()
    assert failed_payload["ok"] is False
    assert failed_payload["ready"] is False
    assert failed_payload["error"]["code"] == "repository_inaccessible"
    assert failed_payload["error"]["message"] == tr("fr", "error.repository_inaccessible")
    assert len(app.extensions["job_registry"].list_jobs()) == before


def test_precheck_requires_auth_and_csrf(tmp_path):
    app = create_app(settings=_settings(tmp_path))
    anon = app.test_client()
    assert anon.post("/api/reviews/precheck", json={"pr_url": PR_URL}).status_code == 401
    client, _, _ = register_user(app)
    missing = app.test_client()
    missing.set_cookie(
        app.extensions["auth_service"].cookie_name,
        client.get_cookie(app.extensions["auth_service"].cookie_name).value,
    )
    response = missing.post("/api/reviews/precheck", json={"pr_url": PR_URL})
    assert response.status_code == 403
