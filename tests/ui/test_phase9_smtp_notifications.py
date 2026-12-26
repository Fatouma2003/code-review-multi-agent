"""Tests Phase 9 : SMTP centralisé, notifications email et historique isolé."""

from __future__ import annotations

import json
import logging
import re
import smtplib
import sqlite3
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from src.ui import create_app
from src.ui.messages import tr
from src.ui.notifications import (
    EmailNotifier,
    NotificationError,
    SmtpConfig,
    SmtpConfigError,
    SmtpConfigStore,
    build_email_content,
    build_test_email_content,
)
from src.ui.presentation import build_review_presentation

from tests.ui.auth_test_support import register_user
from tests.ui.test_codeguard_api import (
    PR_URL,
    RecordingNotifier,
    _write_reports,
    make_fake_runner,
    wait_job,
)

SECRET_PASSWORD = "UltraSecretSmtpPassword!987"
ADMIN_EMAIL = "admin@example.com"


def _settings(tmp_path: Path, **overrides):
    base = dict(
        reports_dir=str(tmp_path / "reports"),
        eval_dir=str(tmp_path / "reports" / "eval"),
        auth_db_path=str(tmp_path / "auth.sqlite3"),
        github_token="",
        google_api_key="",
        smtp_host="",
        smtp_port=587,
        smtp_username="",
        smtp_password="",
        smtp_from="",
        smtp_from_name="CodeGuard AI",
        smtp_use_tls=True,
        smtp_use_ssl=False,
        smtp_timeout_seconds=15,
        smtp_config_path=str(tmp_path / "smtp_config.json"),
        smtp_key_path="",
        app_base_url="http://127.0.0.1:5000",
        cors_allowed_origins="http://localhost:5173",
        llm_max_calls_per_analysis=20,
        dataset_pipeline_enabled=False,
        auth_session_ttl_seconds=3600,
        auth_reset_token_ttl_seconds=1800,
        auth_session_cookie_name="codeguard_session",
        auth_cookie_same_site="Lax",
        auth_cookie_secure=False,
        auth_login_max_attempts=5,
        auth_login_window_seconds=900,
    )
    base.update(overrides)
    return SimpleNamespace(**base)


def _valid_payload(**overrides):
    payload = {
        "host": "smtp.example.com",
        "port": 587,
        "from_addr": "no-reply@example.com",
        "from_name": "CodeGuard AI",
        "username": "bot@example.com",
        "password": SECRET_PASSWORD,
        "security": "starttls",
        "enabled": True,
    }
    payload.update(overrides)
    return payload


class FakeSMTP:
    """Double SMTP local : aucun réseau, aucun email réel."""

    instances: list[FakeSMTP] = []
    sent: list = []
    events: list[tuple] = []

    def __init__(self, host, port, timeout=None):
        self.host = host
        self.port = port
        self.timeout = timeout
        self.closed = False
        FakeSMTP.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def ehlo(self):
        FakeSMTP.events.append(("ehlo", self.host))

    def starttls(self, context=None):
        FakeSMTP.events.append(("starttls", self.host))

    def login(self, user, password):
        FakeSMTP.events.append(("login", user, password))

    def noop(self):
        FakeSMTP.events.append(("noop", self.host))

    def send_message(self, message):
        FakeSMTP.sent.append(message)
        FakeSMTP.events.append(("send", message["To"]))

    def close(self):
        self.closed = True

    @classmethod
    def reset(cls):
        cls.instances = []
        cls.sent = []
        cls.events = []


@pytest.fixture
def fake_smtp(monkeypatch):
    FakeSMTP.reset()
    monkeypatch.setattr("src.ui.notifications.smtplib.SMTP", FakeSMTP)
    return FakeSMTP


def _runner(**kwargs):
    paths = _write_reports(kwargs["output_dir"])
    return {"report_paths": paths, "degraded_agents": [], "llm_calls": 2}


class SelectiveNotifier:
    """Réussit pour Alice, échoue pour Bob, sans jamais exposer de secret."""

    def __init__(self):
        self.calls: list[dict] = []

    def send(self, **kwargs):
        self.calls.append(kwargs)
        if kwargs.get("to") == "bob@example.com":
            raise NotificationError("Échec de l'envoi SMTP (SMTPServerDisconnected).")


def test_smtp_store_encrypts_password_and_never_exposes_it(tmp_path):
    settings = _settings(tmp_path)
    store = SmtpConfigStore(settings)

    public = store.save(_valid_payload())
    assert public["configured"] is True
    assert public["available"] is True
    assert public["source"] == "admin"
    assert public["host"] == "smtp.example.com"
    assert public["port"] == 587
    assert public["from_addr"] == "no-reply@example.com"
    assert public["from_name"] == "CodeGuard AI"
    assert public["security"] == "starttls"
    assert public["password_configured"] is True
    assert "password" not in public
    assert SECRET_PASSWORD not in json.dumps(public)
    assert "password_encrypted" not in json.dumps(public)

    config_path = tmp_path / "smtp_config.json"
    key_path = tmp_path / "smtp_config.json.key"
    assert config_path.is_file()
    assert key_path.is_file()
    raw_text = config_path.read_text(encoding="utf-8")
    assert SECRET_PASSWORD not in raw_text
    record = json.loads(raw_text)
    assert record["password_encrypted"]
    assert record["password_encrypted"] != SECRET_PASSWORD
    assert SECRET_PASSWORD not in key_path.read_text(encoding="utf-8")
    assert store.effective_config().password == SECRET_PASSWORD

    store.update_check(True)
    assert store.public()["last_check_ok"] is True
    updated = store.save(_valid_payload(host="smtp2.example.com", password=None))
    assert updated["host"] == "smtp2.example.com"
    assert updated["last_check_at"] is None
    assert store.effective_config().password == SECRET_PASSWORD

    replaced = store.save(_valid_payload(password="AnotherSecret!456"))
    assert replaced["password_configured"] is True
    assert store.effective_config().password == "AnotherSecret!456"
    assert "AnotherSecret!456" not in config_path.read_text(encoding="utf-8")


def test_smtp_store_validates_configs_and_only_allows_local_no_tls(tmp_path):
    store = SmtpConfigStore(_settings(tmp_path))
    config_path = tmp_path / "smtp_config.json"
    invalid_cases = [
        (_valid_payload(host=""), "smtp_config_invalid"),
        (_valid_payload(host="bad host"), "smtp_config_invalid"),
        (_valid_payload(from_addr="pas-un-email"), "smtp_config_invalid"),
        (_valid_payload(port=0), "smtp_config_invalid"),
        (_valid_payload(port=70000), "smtp_config_invalid"),
        (_valid_payload(port="abc"), "smtp_config_invalid"),
        (_valid_payload(security="unknown"), "smtp_config_invalid"),
        (_valid_payload(from_name="Bad\r\nName"), "smtp_config_invalid"),
        (_valid_payload(username="bad\nuser"), "smtp_config_invalid"),
        (_valid_payload(security="none", host="smtp.example.com"), "smtp_insecure_not_allowed"),
    ]
    for payload, code in invalid_cases:
        with pytest.raises(SmtpConfigError) as excinfo:
            store.save(payload)
        assert excinfo.value.code == code
        assert not config_path.exists()

    local = store.save(
        _valid_payload(
            host="localhost",
            port=1025,
            username="",
            password=None,
            security="none",
        )
    )
    assert local["configured"] is True
    assert local["insecure_local"] is True
    assert local["warning"] == "insecure_local"
    assert local["password_configured"] is False
    assert store.effective_config().is_local_insecure() is True


def test_smtp_admin_disable_and_record_override_environment_fallback(tmp_path):
    env_settings = _settings(
        tmp_path,
        smtp_host="env.example.com",
        smtp_port=587,
        smtp_from="env@example.com",
        smtp_password="EnvSecret!123",
    )
    store = SmtpConfigStore(env_settings)
    public = store.public()
    assert public["configured"] is True
    assert public["source"] == "environment"
    assert public["password_configured"] is True
    assert store.effective_config().host == "env.example.com"

    disabled = store.disable()
    assert disabled["configured"] is False
    assert disabled["enabled"] is False
    assert disabled["source"] == "admin"
    assert store.is_configured() is False
    assert store.effective_config().host == ""

    admin = store.save(_valid_payload(host="admin.example.com", from_addr="admin-from@example.com"))
    assert admin["configured"] is True
    assert admin["source"] == "admin"
    assert store.effective_config().host == "admin.example.com"
    assert store.effective_config().from_addr == "admin-from@example.com"


def test_email_notifier_connection_test_email_ssl_and_local_modes(tmp_path, monkeypatch):
    FakeSMTP.reset()
    monkeypatch.setattr("src.ui.notifications.smtplib.SMTP", FakeSMTP)
    store = SmtpConfigStore(_settings(tmp_path))
    store.save(_valid_payload())
    notifier = EmailNotifier(store)

    notifier.test_connection()
    assert ("starttls", "smtp.example.com") in FakeSMTP.events
    assert ("login", "bot@example.com", SECRET_PASSWORD) in FakeSMTP.events
    assert ("noop", "smtp.example.com") in FakeSMTP.events
    assert FakeSMTP.sent == []

    notifier.send_test(to=ADMIN_EMAIL, language="en", recipient_name="Alice Martin")
    assert len(FakeSMTP.sent) == 1
    message = FakeSMTP.sent[0]
    assert message["To"] == ADMIN_EMAIL
    assert "CodeGuard AI" in message["From"]
    assert "no-reply@example.com" in message["From"]
    assert message["Subject"] == tr("en", "email.test.subject")
    plain = message.get_body(preferencelist=("plain",)).get_content()
    html_body = message.get_body(preferencelist=("html",)).get_content()
    assert "CodeGuard AI" in html_body
    assert "Alice Martin" in plain
    assert SECRET_PASSWORD not in plain and SECRET_PASSWORD not in html_body

    ssl_sent = []
    ssl_events = []

    class FakeSSL(FakeSMTP):
        def __init__(self, host, port, timeout=None, context=None):
            super().__init__(host, port, timeout)
            self.context = context

        def starttls(self, context=None):
            ssl_events.append("starttls")

        def login(self, user, password):
            ssl_events.append(("login", user, password))

        def send_message(self, message):
            ssl_sent.append(message)

    monkeypatch.setattr("src.ui.notifications.smtplib.SMTP_SSL", FakeSSL)
    store.save(_valid_payload(port=465, security="ssl"))
    notifier.send_test(to=ADMIN_EMAIL, language="fr")
    assert len(ssl_sent) == 1
    assert "starttls" not in ssl_events
    assert ("login", "bot@example.com", SECRET_PASSWORD) in ssl_events

    local_events = []
    local_sent = []

    class FakeLocal(FakeSMTP):
        def starttls(self, context=None):
            local_events.append("starttls")

        def login(self, user, password):
            local_events.append("login")

        def send_message(self, message):
            local_sent.append(message)

    monkeypatch.setattr("src.ui.notifications.smtplib.SMTP", FakeLocal)
    store.save(
        _valid_payload(host="127.0.0.1", port=1025, username="", password=None, security="none")
    )
    notifier.send_test(to=ADMIN_EMAIL, language="ar")
    assert len(local_sent) == 1
    assert local_events == []


def test_email_notifier_retries_transient_connect_once_without_duplicate_send(monkeypatch):
    monkeypatch.setattr("src.ui.notifications.time.sleep", lambda _seconds: None)
    sent = []

    class TransientSMTP:
        instances = 0

        def __init__(self, host, port, timeout=None):
            TransientSMTP.instances += 1
            self.number = TransientSMTP.instances
            self.closed = False

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def ehlo(self):
            if self.number == 1:
                raise smtplib.SMTPServerDisconnected("connexion perdue")

        def login(self, user, password):
            pass

        def send_message(self, message):
            sent.append(message)

        def close(self):
            self.closed = True

    monkeypatch.setattr("src.ui.notifications.smtplib.SMTP", TransientSMTP)
    config = SmtpConfig(
        host="smtp.example.com",
        from_addr="bot@example.com",
        use_tls=False,
        timeout_seconds=1,
    )
    EmailNotifier(config).send_test(to=ADMIN_EMAIL, language="fr")
    assert TransientSMTP.instances == 2
    assert len(sent) == 1

    send_attempts = []

    class DisconnectOnSend:
        instances = 0

        def __init__(self, host, port, timeout=None):
            DisconnectOnSend.instances += 1

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def ehlo(self):
            pass

        def send_message(self, message):
            send_attempts.append(message)
            raise smtplib.SMTPServerDisconnected("connexion perdue pendant DATA")

        def close(self):
            pass

    monkeypatch.setattr("src.ui.notifications.smtplib.SMTP", DisconnectOnSend)
    with pytest.raises(NotificationError) as excinfo:
        EmailNotifier(config).send_test(to=ADMIN_EMAIL, language="fr")
    assert DisconnectOnSend.instances == 1
    assert len(send_attempts) == 1
    assert "SMTPServerDisconnected" in str(excinfo.value)
    assert SECRET_PASSWORD not in str(excinfo.value)


def test_admin_smtp_api_requires_admin_csrf_and_protects_secret(tmp_path):
    app = create_app(settings=_settings(tmp_path), runner=_runner)
    anonymous = app.test_client()
    assert anonymous.get("/api/admin/smtp").status_code == 401
    assert anonymous.put("/api/admin/smtp", json=_valid_payload()).status_code == 401

    ordinary, _, _ = register_user(app, email="user@example.com", name="User")
    denied_get = ordinary.get("/api/admin/smtp")
    assert denied_get.status_code == 403
    assert denied_get.get_json()["error"]["code"] == "admin_required"
    denied_put = ordinary.put("/api/admin/smtp", json=_valid_payload())
    assert denied_put.status_code == 403
    assert denied_put.get_json()["error"]["code"] == "admin_required"

    admin, admin_user, _ = register_user(
        app, email=ADMIN_EMAIL, name="Admin", role="admin"
    )
    service = app.extensions["auth_service"]
    no_csrf = app.test_client()
    no_csrf.set_cookie(service.cookie_name, admin.get_cookie(service.cookie_name).value)
    missing_csrf = no_csrf.put("/api/admin/smtp", json=_valid_payload())
    assert missing_csrf.status_code == 403
    assert missing_csrf.get_json()["error"]["code"] == "csrf_failed"

    before = admin.get("/api/admin/smtp")
    assert before.status_code == 200
    assert before.get_json()["smtp"]["configured"] is False

    saved = admin.put("/api/admin/smtp?lang=en", json=_valid_payload())
    assert saved.status_code == 200
    assert saved.get_json()["message"] == tr("en", "smtp.saved")
    assert saved.get_json()["smtp"]["configured"] is True
    assert SECRET_PASSWORD not in saved.get_data(as_text=True)
    assert "password_encrypted" not in saved.get_data(as_text=True)

    fetched = admin.get("/api/admin/smtp?lang=fr")
    assert fetched.status_code == 200
    assert fetched.get_json()["smtp"]["password_configured"] is True
    assert SECRET_PASSWORD not in fetched.get_data(as_text=True)
    assert "password_encrypted" not in fetched.get_data(as_text=True)
    assert "password" not in fetched.get_json()["smtp"]

    public_config = app.test_client().get("/api/config?lang=fr")
    assert public_config.status_code == 200
    assert public_config.get_json()["features"]["notifications"] is True
    assert SECRET_PASSWORD not in public_config.get_data(as_text=True)
    assert "smtp" not in public_config.get_data(as_text=True).lower()

    invalid = admin.put("/api/admin/smtp", json=_valid_payload(from_addr="bad-email"))
    assert invalid.status_code == 400
    assert invalid.get_json()["error"]["code"] == "smtp_config_invalid"

    disabled = admin.delete("/api/admin/smtp?lang=fr")
    assert disabled.status_code == 200
    assert disabled.get_json()["smtp"]["configured"] is False
    assert app.test_client().get("/api/config?lang=fr").get_json()["features"]["notifications"] is False


def test_admin_smtp_test_routes_update_status_and_hide_errors(tmp_path, monkeypatch, caplog):
    app = create_app(settings=_settings(tmp_path), runner=_runner)
    admin, _, _ = register_user(app, email=ADMIN_EMAIL, name="Admin", role="admin")

    not_configured = admin.post("/api/admin/smtp/test?lang=fr")
    assert not_configured.status_code == 400
    assert not_configured.get_json()["error"]["code"] == "smtp_not_configured"
    status = admin.get("/api/admin/smtp?lang=fr").get_json()["smtp"]
    assert status["last_check_at"]
    assert status["last_check_ok"] is False
    assert status["last_check_error"] == "smtp_not_configured"

    FakeSMTP.reset()
    monkeypatch.setattr("src.ui.notifications.smtplib.SMTP", FakeSMTP)
    saved = admin.put("/api/admin/smtp", json=_valid_payload())
    assert saved.status_code == 200
    assert saved.get_json()["smtp"]["last_check_at"] is None

    connected = admin.post("/api/admin/smtp/test?lang=en")
    assert connected.status_code == 200
    assert connected.get_json()["message"] == tr("en", "smtp.test.ok")
    assert connected.get_json()["smtp"]["last_check_ok"] is True
    assert connected.get_json()["smtp"]["last_check_error"] is None
    assert FakeSMTP.sent == []

    bad_recipient = admin.post("/api/admin/smtp/test-email", json={"to": "bad"})
    assert bad_recipient.status_code == 400
    assert bad_recipient.get_json()["error"]["code"] == "invalid_email"

    test_email = admin.post("/api/admin/smtp/test-email?lang=fr", json={})
    assert test_email.status_code == 200
    assert test_email.get_json()["message"] == tr("fr", "smtp.test.email_sent")
    assert SECRET_PASSWORD not in test_email.get_data(as_text=True)
    assert len(FakeSMTP.sent) == 1
    message = FakeSMTP.sent[0]
    assert message["To"] == ADMIN_EMAIL
    assert message["Subject"] == tr("fr", "email.test.subject")
    plain = message.get_body(preferencelist=("plain",)).get_content()
    html_body = message.get_body(preferencelist=("html",)).get_content()
    assert SECRET_PASSWORD not in plain and SECRET_PASSWORD not in html_body
    assert "CodeGuard AI" in html_body

    class FailingSMTP:
        def __init__(self, *args, **kwargs):
            raise OSError(f"boom {SECRET_PASSWORD}")

    monkeypatch.setattr("src.ui.notifications.smtplib.SMTP", FailingSMTP)
    caplog.clear()
    with caplog.at_level(logging.ERROR):
        failed = admin.post("/api/admin/smtp/test?lang=fr")
    assert failed.status_code == 502
    assert failed.get_json()["error"]["code"] == "smtp_connection_failed"
    assert SECRET_PASSWORD not in failed.get_data(as_text=True)
    assert SECRET_PASSWORD not in caplog.text
    failed_status = admin.get("/api/admin/smtp?lang=fr").get_json()["smtp"]
    assert failed_status["last_check_ok"] is False
    assert failed_status["last_check_error"] == "smtp_connection_failed"
    assert failed_status["last_check_at"]

    caplog.clear()
    with caplog.at_level(logging.ERROR):
        failed_email = admin.post("/api/admin/smtp/test-email?lang=fr", json={"to": ADMIN_EMAIL})
    assert failed_email.status_code == 502
    assert failed_email.get_json()["error"]["code"] == "smtp_test_failed"
    assert SECRET_PASSWORD not in failed_email.get_data(as_text=True)
    assert SECRET_PASSWORD not in caplog.text
    failed_email_status = admin.get("/api/admin/smtp?lang=fr").get_json()["smtp"]
    assert failed_email_status["last_check_ok"] is False
    assert failed_email_status["last_check_error"] == "smtp_test_failed"


def test_review_notification_blocked_without_smtp_and_precheck_warns(tmp_path, monkeypatch):
    app = create_app(settings=_settings(tmp_path), runner=_runner)
    registry = app.extensions["job_registry"]
    client, _, _ = register_user(app, email="alice@example.com", name="Alice Martin")

    from src.services.github_service import GitHubService as RealGitHubService

    class FakeGitHub:
        parse_pr_url = staticmethod(RealGitHubService.parse_pr_url)

        def __init__(self, token=None, timeout=None):
            pass

        def get_pull_request(self, owner, repository, number):
            return {
                "owner": owner,
                "repository": repository,
                "number": number,
                "title": "Feature",
                "state": "open",
                "html_url": PR_URL,
                "base_branch": "main",
                "head_branch": "feature",
            }

    monkeypatch.setattr("src.ui.api.GitHubService", FakeGitHub)
    precheck = client.post(
        "/api/reviews/precheck",
        json={"pr_url": PR_URL, "notify_email": "alice@example.com"},
    )
    assert precheck.status_code == 200
    payload = precheck.get_json()
    assert "smtp_not_configured" in payload["warnings"]
    assert payload["notification"] == {"requested": True, "configured": False}
    assert registry.list_jobs() == []

    wrong_owner = client.post(
        "/api/reviews/precheck",
        json={"pr_url": PR_URL, "notify_email": "bob@example.com"},
    )
    assert wrong_owner.status_code == 400
    assert wrong_owner.get_json()["error"]["code"] == "notification_email_not_verified"

    rejected = client.post(
        "/api/reviews",
        json={"pr_url": PR_URL, "notify_email": "alice@example.com"},
    )
    assert rejected.status_code == 400
    assert rejected.get_json()["error"]["code"] == "smtp_not_configured"
    assert registry.list_jobs() == []
    assert client.get("/api/config?lang=fr").get_json()["features"]["notifications"] is False

    launchable = client.post("/api/reviews", json={"pr_url": PR_URL})
    assert launchable.status_code == 202
    assert launchable.get_json()["notification_requested"] is False
    job = wait_job(registry, launchable.get_json()["id"])
    assert job["status"] == "done"
    assert job["notification_status"] == "disabled"

    app.extensions["smtp_config_store"].save(_valid_payload())
    configured = client.post(
        "/api/reviews/precheck",
        json={"pr_url": PR_URL, "notify_email": "alice@example.com"},
    )
    assert configured.status_code == 200
    assert "smtp_not_configured" not in configured.get_json()["warnings"]
    assert configured.get_json()["notification"] == {"requested": True, "configured": True}


def test_notification_waits_for_real_finish_and_is_not_duplicated(tmp_path):
    notifier = RecordingNotifier()
    import threading

    started = threading.Event()
    release = threading.Event()

    def blocking_runner(**kwargs):
        started.set()
        release.wait(timeout=5)
        paths = _write_reports(kwargs["output_dir"])
        return {"report_paths": paths, "degraded_agents": [], "llm_calls": 2}

    app = create_app(
        settings=_settings(
            tmp_path,
            smtp_host="smtp.example.com",
            smtp_from="bot@example.com",
        ),
        runner=blocking_runner,
        notifier=notifier,
    )
    registry = app.extensions["job_registry"]
    client, _, _ = register_user(app, email="alice@example.com", name="Alice Martin")
    response = client.post(
        "/api/reviews",
        json={"pr_url": PR_URL, "notify_email": "alice@example.com", "language": "en"},
    )
    assert response.status_code == 202
    job_id = response.get_json()["id"]
    assert started.wait(timeout=5)
    time.sleep(0.15)
    running = registry.get(job_id)
    assert running["status"] == "running"
    assert running["notification_status"] == "pending"
    assert notifier.calls == []

    release.set()
    job = wait_job(registry, job_id)
    assert job["status"] == "done"
    assert job["notification_status"] == "sent"
    assert len(notifier.calls) == 1
    call = notifier.calls[0]
    assert call["to"] == "alice@example.com"
    assert call["recipient_name"] == "Alice Martin"
    assert call["language"] == "en"
    assert call["presentation"]["id"] == job_id
    assert call["presentation"]["job_status"] == "done"
    assert "raw" not in call["presentation"]

    registry._notify(job_id)
    assert len(notifier.calls) == 1


def test_analysis_failure_still_sends_terminal_notification(tmp_path):
    notifier = RecordingNotifier()
    failing_runner = make_fake_runner(fail_message="Analyse interrompue par erreur interne.")
    app = create_app(
        settings=_settings(
            tmp_path,
            smtp_host="smtp.example.com",
            smtp_from="bot@example.com",
        ),
        runner=failing_runner,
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
    assert job["status"] == "error"
    assert job["notification_status"] == "sent"
    assert len(notifier.calls) == 1
    assert notifier.calls[0]["presentation"]["status"] == "error"
    assert notifier.calls[0]["presentation"]["job_status"] == "error"


def test_smtp_failure_preserves_analysis_and_history_isolated_and_masked(tmp_path):
    notifier = SelectiveNotifier()
    app = create_app(
        settings=_settings(
            tmp_path,
            smtp_host="smtp.example.com",
            smtp_from="bot@example.com",
        ),
        runner=_runner,
        notifier=notifier,
    )
    registry = app.extensions["job_registry"]
    alice, alice_user, _ = register_user(app, email="alice@example.com", name="Alice")
    bob, bob_user, _ = register_user(app, email="bob@example.com", name="Bob")

    alice_response = alice.post(
        "/api/reviews",
        json={"pr_url": PR_URL, "notify_email": "alice@example.com"},
    )
    bob_response = bob.post(
        "/api/reviews",
        json={"pr_url": PR_URL, "notify_email": "bob@example.com"},
    )
    assert alice_response.status_code == 202 and bob_response.status_code == 202
    alice_job = wait_job(registry, alice_response.get_json()["id"])
    bob_job = wait_job(registry, bob_response.get_json()["id"])
    assert alice_job["status"] == "done" and alice_job["notification_status"] == "sent"
    assert bob_job["status"] == "done" and bob_job["notification_status"] == "failed"
    assert "SMTPServerDisconnected" in (bob_job["notification_error"] or "")
    assert "UltraSecret" not in (bob_job["notification_error"] or "")
    bob_detail = bob.get(f"/api/reviews/{bob_job['id']}?lang=fr")
    assert bob_detail.status_code == 200
    assert bob_detail.get_json()["job_status"] == "done"
    assert bob_detail.get_json()["status"] == "attention_required"
    assert bob_detail.get_json()["notification"]["status"] == "failed"

    alice_history = alice.get("/api/notifications?lang=fr")
    assert alice_history.status_code == 200
    alice_payload = alice_history.get_json()
    assert alice_payload["total"] == 1
    assert [item["review_id"] for item in alice_payload["items"]] == [alice_job["id"]]
    item = alice_payload["items"][0]
    assert item["recipient_email_masked"] == "a***@example.com"
    assert item["status"] == "sent"
    assert item["status_label"] == tr("fr", "notification.history.status_sent")
    assert item["type"] == "analysis_finished"
    assert item["type_label"] == tr("fr", "notification.history.type_analysis")
    assert item["date"]
    assert "alice@example.com" not in alice_history.get_data(as_text=True)
    assert bob_job["id"] not in alice_history.get_data(as_text=True)

    bob_history = bob.get("/api/notifications?lang=en")
    assert bob_history.status_code == 200
    bob_payload = bob_history.get_json()
    assert bob_payload["total"] == 1
    bob_item = bob_payload["items"][0]
    assert bob_item["review_id"] == bob_job["id"]
    assert bob_item["recipient_email_masked"] == "b***@example.com"
    assert bob_item["status"] == "failed"
    assert bob_item["status_label"] == tr("en", "notification.history.status_failed")
    assert "bob@example.com" not in bob_history.get_data(as_text=True)
    assert alice_job["id"] not in bob_history.get_data(as_text=True)

    admin, _, _ = register_user(app, email=ADMIN_EMAIL, name="Admin", role="admin")
    admin_history = admin.get("/api/notifications?lang=fr").get_json()
    assert admin_history["total"] == 0


def test_pending_notification_history_status_is_reported(tmp_path):
    notifier = RecordingNotifier()
    import threading

    started = threading.Event()
    release = threading.Event()

    def blocking_runner(**kwargs):
        started.set()
        release.wait(timeout=5)
        paths = _write_reports(kwargs["output_dir"])
        return {"report_paths": paths, "degraded_agents": [], "llm_calls": 2}

    app = create_app(
        settings=_settings(tmp_path, smtp_host="smtp.example.com", smtp_from="bot@example.com"),
        runner=blocking_runner,
        notifier=notifier,
    )
    registry = app.extensions["job_registry"]
    client, _, _ = register_user(app)
    response = client.post(
        "/api/reviews",
        json={"pr_url": PR_URL, "notify_email": "alice@example.com"},
    )
    assert response.status_code == 202
    job_id = response.get_json()["id"]
    assert started.wait(timeout=5)
    history = client.get("/api/notifications?lang=fr").get_json()
    assert history["items"][0]["review_id"] == job_id
    assert history["items"][0]["status"] == "pending"
    assert history["items"][0]["status_label"] == tr("fr", "notification.history.status_pending")
    release.set()
    job = wait_job(registry, job_id)
    assert job["notification_status"] == "sent"
    after = client.get("/api/notifications?lang=fr").get_json()
    assert after["items"][0]["status"] == "sent"


def test_per_user_notification_preferences_require_account_email(tmp_path):
    app = create_app(settings=_settings(tmp_path), runner=_runner)
    alice, alice_user, _ = register_user(app, email="alice@example.com", name="Alice")
    bob, bob_user, _ = register_user(app, email="bob@example.com", name="Bob")

    wrong = alice.put(
        "/api/auth/preferences",
        json={"notification_preferences": {"email": "bob@example.com", "prefer_email": True}},
    )
    assert wrong.status_code == 400
    assert wrong.get_json()["error"]["code"] == "notification_email_not_verified"
    assert alice.get("/api/auth/me").get_json()["preferences"]["notification_preferences"] == {
        "email": "",
        "prefer_email": False,
    }

    saved = alice.put(
        "/api/auth/preferences",
        json={"notification_preferences": {"email": "ALICE@example.com", "prefer_email": True}},
    )
    assert saved.status_code == 200
    assert saved.get_json()["preferences"]["notification_preferences"]["prefer_email"] is True
    bob_prefs = bob.get("/api/auth/me").get_json()["preferences"]["notification_preferences"]
    assert bob_prefs == {"email": "", "prefer_email": False}

    invalid = alice.put(
        "/api/auth/preferences",
        json={"notification_preferences": {"email": "not-an-email"}},
    )
    assert invalid.status_code == 400
    assert invalid.get_json()["error"]["code"] == "invalid_email"
    missing_email = bob.put(
        "/api/auth/preferences",
        json={"notification_preferences": {"prefer_email": True}},
    )
    assert missing_email.status_code == 400
    assert missing_email.get_json()["error"]["code"] == "invalid_email"

    db_path = app.config["UI_SETTINGS"].auth_db_path
    with sqlite3.connect(db_path) as connection:
        connection.execute(
            "UPDATE user_preferences SET notification_preferences = ? WHERE user_id = ?",
            (
                json.dumps({"email": "bob@example.com", "prefer_email": True}),
                int(alice_user["id"]),
            ),
        )
        connection.commit()
    legacy = alice.get("/api/auth/me").get_json()["preferences"]["notification_preferences"]
    assert legacy == {"email": "", "prefer_email": False}
    sanitized = alice.put("/api/auth/preferences", json={"language": "fr"})
    assert sanitized.status_code == 200
    assert sanitized.get_json()["preferences"]["notification_preferences"] == {
        "email": "",
        "prefer_email": False,
    }
    with sqlite3.connect(db_path) as connection:
        stored = connection.execute(
            "SELECT notification_preferences FROM user_preferences WHERE user_id = ?",
            (int(alice_user["id"]),),
        ).fetchone()[0]
    assert json.loads(stored) == {"email": "", "prefer_email": False}


def test_email_templates_are_localized_branded_and_free_of_sensitive_data(tmp_path):
    from src.ui.jobs import JobRegistry

    from tests.ui.test_codeguard_api import make_done_job

    job_id, _ = make_done_job(tmp_path)
    registry = JobRegistry(str(tmp_path / "reports"))
    presentation = build_review_presentation(
        registry, registry.get(job_id), "fr", include_raw=False
    )
    presentation["project_name"] = '<script>alert("x")</script> demo/shop'

    for language, button in [
        ("fr", tr("fr", "email.button")),
        ("en", tr("en", "email.button")),
        ("ar", tr("ar", "email.button")),
    ]:
        content = build_email_content(
            presentation,
            language,
            "http://localhost:5000/",
            recipient_name='<b>Alice</b>',
        )
        assert content["subject"] == tr(language, f"email.subject.{'partial' if presentation['partial'] else 'done'}")
        assert f"/reports?review={job_id}&lang={language}" in content["body"]
        assert f"/reports?review={job_id}&amp;lang={language}" in content["html"]
        assert "CodeGuard AI" in content["html"]
        assert "CG" in content["html"]
        assert button in content["html"]
        assert f'lang="{language}"' in content["html"]
        assert f'dir="{"rtl" if language == "ar" else "ltr"}"' in content["html"]
        assert "&lt;script&gt;" in content["html"]
        assert "&lt;b&gt;Alice&lt;/b&gt;" in content["html"]
        assert '<script>alert' not in content["html"]
        assert "SUPERSECRET" not in content["body"] and "SUPERSECRET" not in content["html"]
        assert "ghp_" not in content["body"] and "ghp_" not in content["html"]
        assert "def run" not in content["body"] and "def run" not in content["html"]
        assert "api_key" not in content["body"] and "api_key" not in content["html"]

    test_content = build_test_email_content("ar", "http://localhost:5000")
    assert test_content["subject"] == tr("ar", "email.test.subject")
    assert 'dir="rtl"' in test_content["html"]
    assert "CodeGuard AI" in test_content["html"]


def test_password_reset_reuses_central_smtp_and_reports_honest_delivery(tmp_path, monkeypatch):
    FakeSMTP.reset()
    monkeypatch.setattr("src.ui.notifications.smtplib.SMTP", FakeSMTP)
    app = create_app(settings=_settings(tmp_path), runner=_runner)
    client, _, _ = register_user(app, email="alice@example.com", name="Alice")
    unavailable = client.post(
        "/api/auth/forgot-password", json={"email": "alice@example.com", "language": "fr"}
    )
    assert unavailable.status_code == 200
    assert unavailable.get_json()["delivery_configured"] is False
    assert FakeSMTP.sent == []
    assert client.get("/api/config?lang=fr").get_json()["features"]["password_reset_delivery"] is False

    app.extensions["smtp_config_store"].save(_valid_payload())
    available = client.post(
        "/api/auth/forgot-password", json={"email": "alice@example.com", "language": "en"}
    )
    assert available.status_code == 200
    assert available.get_json()["delivery_configured"] is True
    assert len(FakeSMTP.sent) == 1
    message = FakeSMTP.sent[0]
    assert message["To"] == "alice@example.com"
    assert message["Subject"] == tr("en", "email.reset.subject")
    body = message.get_body(preferencelist=("plain",)).get_content()
    match = re.search(r"reset-password\?token=([A-Za-z0-9_\-]+)", body)
    assert match is not None
    assert SECRET_PASSWORD not in body
    assert SECRET_PASSWORD not in available.get_data(as_text=True)
    assert client.get("/api/config?lang=fr").get_json()["features"]["password_reset_delivery"] is True

    app.extensions["smtp_config_store"].disable()
    disabled = client.post(
        "/api/auth/forgot-password", json={"email": "alice@example.com", "language": "fr"}
    )
    assert disabled.status_code == 200
    assert disabled.get_json()["delivery_configured"] is False
    assert len(FakeSMTP.sent) == 1
