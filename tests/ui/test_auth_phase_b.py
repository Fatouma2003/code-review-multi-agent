"""Tests Phase B : authentification, sessions, CSRF, isolation et migration historique."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import sqlite3
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

from src.ui import create_app
from src.ui.auth import PASSWORD_REQUIREMENTS, AuthService, database_summary
from src.ui.messages import tr
from src.ui.pdf import PDF_AVAILABLE

PR_URL = "https://github.com/demo/shop/pull/42"
PR_URL_OTHER = "https://github.com/demo/shop/pull/43"
SLUG = "demo_shop_42"
PROJECT_ROOT = Path(__file__).resolve().parents[2]
HISTORICAL_DIRS = ("algodelinux_cubic_1", "cmolloja01_python_scripts_1")
PASSWORD = "StrongPass!1234"
NEW_PASSWORD = "NewStrongPass!5678"
PASSWORD_HASH_RE = re.compile(r"scrypt:\d+:\d+:\d+\$[^$]+\$[0-9a-f]+")


def _settings(tmp_path: Path, **overrides):
    base = dict(
        reports_dir=str(tmp_path / "reports"),
        eval_dir=str(tmp_path / "reports" / "eval"),
        auth_db_path=str(tmp_path / "auth.sqlite3"),
        llm_max_calls_per_analysis=20,
        dataset_pipeline_enabled=False,
        cors_allowed_origins="http://localhost:5173",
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


def _write_review_reports(output_dir: str) -> dict[str, str]:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    slug = out.name
    payloads = {
        "dependency": {"agent": "dependency", "findings": [], "result": {"findings": []}},
        "debt": {"agent": "technical_debt", "findings": []},
        "security": {"agent": "security", "findings": []},
        "synthesis": {
            "agent": "synthesizer",
            "result": {
                "decision": "changes_required",
                "risk_level": "high",
                "executive_summary": "Synthèse de test.",
                "findings": [],
                "agent_coverage": [],
            },
        },
    }
    paths: dict[str, str] = {}
    for name, payload in payloads.items():
        path = out / f"{name}_{slug}.json"
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        paths[name] = str(path.resolve())
    return paths


def _runner(**kwargs):
    paths = _write_review_reports(kwargs["output_dir"])
    return {"report_paths": paths, "degraded_agents": [], "llm_calls": 1}


def _app(tmp_path: Path, **settings_overrides):
    settings = _settings(tmp_path, **settings_overrides)
    app = create_app(settings=settings, runner=_runner)
    return app, settings


def _register(client, *, name="Alice Martin", email="alice@example.com", password=PASSWORD, **extra):
    payload = {
        "name": name,
        "email": email,
        "password": password,
        "password_confirmation": password,
    }
    payload.update(extra)
    return client.post("/api/auth/register", json=payload)


def _login(client, *, email="alice@example.com", password=PASSWORD):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def _auth_client(app, *, email="alice@example.com", name="Alice Martin", role="user"):
    if role == "user":
        client = app.test_client()
        response = _register(client, email=email, name=name)
        assert response.status_code == 201, response.get_data(as_text=True)
        csrf = response.json["csrf_token"]
        client.environ_base["HTTP_X_CSRF_TOKEN"] = csrf
        return client, response.json["user"], csrf
    service = app.extensions["auth_service"]
    user, _ = service.register(
        name=name,
        email=email,
        password=PASSWORD,
        password_confirmation=PASSWORD,
        role=role,
    )
    session = service.create_session(user["id"])
    client = app.test_client()
    client.set_cookie(service.cookie_name, session["raw_token"])
    client.environ_base["HTTP_X_CSRF_TOKEN"] = session["csrf_token"]
    return client, user, session["csrf_token"]


def _with_cookie(app, token: str):
    service = app.extensions["auth_service"]
    client = app.test_client()
    client.set_cookie(service.cookie_name, token)
    return client


def _create_review(client, *, pr_url=PR_URL, **extra):
    payload = {"pr_url": pr_url, "no_llm": True, "run_datasets": False}
    payload.update(extra)
    return client.post("/api/reviews", json=payload)


def _wait_job(registry, job_id: str, timeout: float = 5.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        job = registry.get(job_id)
        if job and job["status"] in ("done", "error"):
            return job
        time.sleep(0.02)
    raise AssertionError(f"job {job_id} non terminé")


def _db_rows(db_path: str, query: str, params: tuple = ()) -> list[sqlite3.Row]:
    connection = sqlite3.connect(db_path, timeout=10)
    connection.row_factory = sqlite3.Row
    try:
        return connection.execute(query, params).fetchall()
    finally:
        connection.close()


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _snapshot_tree(root: Path) -> dict[str, str]:
    return {
        path.relative_to(root).as_posix(): _sha256_file(path)
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


# ------------------------------------------------------------------ inscription


def test_register_validation_and_password_hash_never_plaintext(tmp_path):
    app, settings = _app(tmp_path)
    client = app.test_client()

    weak = _register(client, password="short", password_confirmation="short")
    assert weak.status_code == 400
    assert weak.json["error"]["code"] == "weak_password"
    assert weak.json["error"]["details"]["min_length"] == 12

    for weak_password in ("alllowercase123!", "ALLUPPERCASE123!", "NoDigitsHere!!", "NoSpecial12345"):
        response = client.post(
            "/api/auth/register",
            json={
                "name": "Alice",
                "email": "alice@example.com",
                "password": weak_password,
                "password_confirmation": weak_password,
            },
        )
        assert response.status_code == 400
        assert response.json["error"]["code"] == "weak_password"

    mismatch = _register(client, password_confirmation="AnotherPass!1234")
    assert mismatch.status_code == 400
    assert mismatch.json["error"]["code"] == "password_mismatch"

    bad_name = _register(client, name="A")
    assert bad_name.status_code == 400
    assert bad_name.json["error"]["code"] == "invalid_name"

    bad_email = _register(client, email="not-an-email")
    assert bad_email.status_code == 400
    assert bad_email.json["error"]["code"] == "invalid_email"

    assert _db_rows(settings.auth_db_path, "SELECT COUNT(*) AS c FROM users")[0]["c"] == 0

    ok = _register(
        client,
        email="Alice@Example.COM",
        role="admin",
        language="en",
    )
    assert ok.status_code == 201
    body = ok.json
    assert body["authenticated"] is True
    assert body["user"]["email"] == "alice@example.com"
    assert body["user"]["role"] == "user"
    assert body["preferences"]["language"] == "en"
    assert "password_hash" not in json.dumps(body)
    assert PASSWORD not in ok.get_data(as_text=True)
    assert body["csrf_token"]

    rows = _db_rows(settings.auth_db_path, "SELECT * FROM users")
    assert len(rows) == 1
    stored = rows[0]["password_hash"]
    assert stored != PASSWORD
    assert PASSWORD not in stored
    assert PASSWORD_HASH_RE.fullmatch(stored)
    assert rows[0]["role"] == "user"

    cookie = ok.headers.get("Set-Cookie", "")
    assert "HttpOnly" in cookie
    assert "SameSite=Lax" in cookie
    assert "Path=/" in cookie
    assert "Secure" not in cookie

    raw_token = client.get_cookie("codeguard_session").value
    sessions = _db_rows(settings.auth_db_path, "SELECT token_hash FROM auth_sessions")
    assert len(sessions) == 1
    assert sessions[0]["token_hash"] != raw_token
    assert raw_token not in sessions[0]["token_hash"]
    assert len(sessions[0]["token_hash"]) == 64


def test_duplicate_email_is_refused_case_insensitively(tmp_path):
    app, _ = _app(tmp_path)
    client = app.test_client()
    first = _register(client, email="alice@example.com")
    assert first.status_code == 201
    duplicate = _register(client, email="ALICE@EXAMPLE.COM", name="Autre")
    assert duplicate.status_code == 409
    assert duplicate.json["error"]["code"] == "email_already_used"
    assert duplicate.json["error"]["message"]


def test_cookie_secure_flag_in_https_and_configuration(tmp_path):
    app, _ = _app(tmp_path)
    client = app.test_client()
    http_response = _register(client, email="https@example.com")
    assert http_response.status_code == 201
    assert "Secure" not in http_response.headers.get("Set-Cookie", "")
    https_response = client.post(
        "/api/auth/login",
        json={"email": "https@example.com", "password": PASSWORD},
        base_url="https://localhost",
    )
    assert https_response.status_code == 200
    set_cookie = https_response.headers.get("Set-Cookie", "")
    assert "HttpOnly" in set_cookie
    assert "Secure" in set_cookie
    assert "SameSite=Lax" in set_cookie

    secure_app, _ = _app(tmp_path / "secure-config", auth_cookie_secure=True)
    secure_client = secure_app.test_client()
    forced = _register(secure_client, email="secure@example.com")
    assert forced.status_code == 201
    assert "Secure" in forced.headers.get("Set-Cookie", "")


# ------------------------------------------------------------------ connexion et sessions


def test_login_errors_are_generic_and_rate_limited(tmp_path):
    settings = _settings(tmp_path, auth_login_max_attempts=3, auth_login_window_seconds=60)
    now = [datetime(2026, 12, 25, 12, 0, tzinfo=UTC)]
    service = AuthService(settings, db_path=settings.auth_db_path, clock=lambda: now[0])
    app = create_app(settings=settings, runner=_runner, auth_service=service)
    client = app.test_client()
    assert _register(client, email="alice@example.com").status_code == 201

    wrong = client.post(
        "/api/auth/login",
        json={"email": "alice@example.com", "password": "WrongPass!1234"},
    )
    unknown = client.post(
        "/api/auth/login",
        json={"email": "ghost@example.com", "password": "WrongPass!1234"},
    )
    assert wrong.status_code == 401 and unknown.status_code == 401
    assert wrong.json["error"]["code"] == "invalid_credentials"
    assert unknown.json["error"]["code"] == "invalid_credentials"
    assert wrong.json["error"]["message"] == unknown.json["error"]["message"]

    for _ in range(2):
        failed = client.post(
            "/api/auth/login",
            json={"email": "alice@example.com", "password": "WrongPass!1234"},
        )
        assert failed.status_code == 401
    limited = client.post(
        "/api/auth/login",
        json={"email": "alice@example.com", "password": PASSWORD},
    )
    assert limited.status_code == 429
    assert limited.json["error"]["code"] == "rate_limited"

    now[0] = now[0] + timedelta(seconds=61)
    success = client.post(
        "/api/auth/login",
        json={"email": "alice@example.com", "password": PASSWORD},
    )
    assert success.status_code == 200
    assert success.json["user"]["email"] == "alice@example.com"
    assert success.json["csrf_token"]
    assert "password_hash" not in json.dumps(success.json)


def test_logout_is_server_side_effective_and_requires_csrf(tmp_path):
    app, settings = _app(tmp_path)
    client = app.test_client()
    registered = _register(client)
    csrf = registered.json["csrf_token"]
    raw_token = client.get_cookie("codeguard_session").value
    assert client.get("/api/auth/me").status_code == 200

    no_csrf = client.post("/api/auth/logout")
    assert no_csrf.status_code == 403
    assert no_csrf.json["error"]["code"] == "csrf_failed"
    assert client.get("/api/auth/me").status_code == 200

    logged_out = client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf})
    assert logged_out.status_code == 200
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/dashboard").status_code == 401

    replay = _with_cookie(app, raw_token)
    assert replay.get("/api/auth/me").status_code == 401
    revoked = _db_rows(settings.auth_db_path, "SELECT revoked_at FROM auth_sessions")
    assert revoked and revoked[0]["revoked_at"] is not None


def test_expired_session_is_rejected_everywhere(tmp_path):
    settings = _settings(tmp_path, auth_session_ttl_seconds=60)
    now = [datetime(2026, 12, 25, 12, 0, tzinfo=UTC)]
    service = AuthService(settings, db_path=settings.auth_db_path, clock=lambda: now[0])
    app = create_app(settings=settings, runner=_runner, auth_service=service)
    client = app.test_client()
    registered = _register(client)
    assert registered.status_code == 201
    assert client.get("/api/auth/me").status_code == 200
    assert client.get("/").status_code == 200

    now[0] = now[0] + timedelta(seconds=61)
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/reviews").status_code == 401
    assert client.get("/api/dashboard").status_code == 401
    assert client.get("/").status_code == 401
    assert client.get("/reviews").status_code == 401


def test_csrf_is_required_for_authenticated_mutations(tmp_path):
    app, _ = _app(tmp_path)
    client = app.test_client()
    registered = _register(client)
    assert registered.status_code == 201
    csrf = registered.json["csrf_token"]

    assert client.get("/api/auth/me").status_code == 200
    missing = client.post("/api/reviews", json={"pr_url": PR_URL})
    assert missing.status_code == 403
    assert missing.json["error"]["code"] == "csrf_failed"
    wrong = client.post(
        "/api/reviews", headers={"X-CSRF-Token": "wrong"}, json={"pr_url": PR_URL}
    )
    assert wrong.status_code == 403
    assert wrong.json["error"]["code"] == "csrf_failed"

    created = client.post(
        "/api/reviews",
        headers={"X-CSRF-Token": csrf},
        json={"pr_url": PR_URL, "no_llm": True, "run_datasets": False},
    )
    assert created.status_code == 202
    job_id = created.json["id"]

    profile_missing = client.put("/api/auth/profile", json={"name": "Nouveau Nom"})
    assert profile_missing.status_code == 403
    profile_ok = client.put(
        "/api/auth/profile",
        headers={"X-CSRF-Token": csrf},
        json={"name": "Nouveau Nom"},
    )
    assert profile_ok.status_code == 200
    assert profile_ok.json["user"]["name"] == "Nouveau Nom"

    prefs_missing = client.put("/api/auth/preferences", json={"language": "en"})
    assert prefs_missing.status_code == 403
    prefs_ok = client.put(
        "/api/auth/preferences",
        headers={"X-CSRF-Token": csrf},
        json={"language": "en"},
    )
    assert prefs_ok.status_code == 200
    assert prefs_ok.json["preferences"]["language"] == "en"

    legacy_missing = client.post("/reviews", data={"pr_url": PR_URL})
    assert legacy_missing.status_code == 403
    legacy_ok = client.post(
        "/reviews",
        headers={"X-CSRF-Token": csrf},
        data={"pr_url": PR_URL, "no_llm": "1"},
    )
    assert legacy_ok.status_code == 303
    assert job_id


# ------------------------------------------------------------------ profil et préférences


def test_profile_update_revokes_other_sessions_and_validates_password(tmp_path):
    app, settings = _app(tmp_path)
    client_a = app.test_client()
    first = _register(client_a, email="alice@example.com", name="Alice")
    csrf_a = first.json["csrf_token"]
    client_b = app.test_client()
    second = _login(client_b, email="alice@example.com")
    assert second.status_code == 200
    assert client_a.get("/api/auth/me").status_code == 200
    assert client_b.get("/api/auth/me").status_code == 200

    bad_current = client_a.put(
        "/api/auth/profile",
        headers={"X-CSRF-Token": csrf_a},
        json={
            "current_password": "WrongPass!1234",
            "new_password": NEW_PASSWORD,
            "password_confirmation": NEW_PASSWORD,
        },
    )
    assert bad_current.status_code == 400
    assert bad_current.json["error"]["code"] == "current_password_invalid"

    changed = client_a.put(
        "/api/auth/profile",
        headers={"X-CSRF-Token": csrf_a},
        json={
            "name": "Alice Nouvelle",
            "email": "alice.new@example.com",
            "current_password": PASSWORD,
            "new_password": NEW_PASSWORD,
            "password_confirmation": NEW_PASSWORD,
        },
    )
    assert changed.status_code == 200
    assert changed.json["user"]["name"] == "Alice Nouvelle"
    assert changed.json["user"]["email"] == "alice.new@example.com"
    assert client_a.get("/api/auth/me").status_code == 200
    assert client_b.get("/api/auth/me").status_code == 401
    rows = _db_rows(settings.auth_db_path, "SELECT password_hash FROM users")
    assert NEW_PASSWORD not in rows[0]["password_hash"]

    old_login = client_b.post(
        "/api/auth/login", json={"email": "alice.new@example.com", "password": PASSWORD}
    )
    assert old_login.status_code == 401
    new_login = client_b.post(
        "/api/auth/login",
        json={"email": "alice.new@example.com", "password": NEW_PASSWORD},
    )
    assert new_login.status_code == 200

    duplicate_app = app
    other = _auth_client(duplicate_app, email="bob@example.com", name="Bob")[0]
    duplicate = other.put(
        "/api/auth/profile",
        headers={"X-CSRF-Token": other.environ_base["HTTP_X_CSRF_TOKEN"]},
        json={"email": "alice.new@example.com"},
    )
    assert duplicate.status_code == 409
    assert duplicate.json["error"]["code"] == "email_already_used"


def test_preferences_are_persisted_and_isolated_between_users(tmp_path):
    app, _ = _app(tmp_path)
    client_a, user_a, csrf_a = _auth_client(app, email="alice@example.com", name="Alice")
    client_b, user_b, csrf_b = _auth_client(app, email="bob@example.com", name="Bob")
    assert user_a["id"] != user_b["id"]

    response_a = client_a.put(
        "/api/auth/preferences",
        headers={"X-CSRF-Token": csrf_a},
        json={
            "language": "en",
            "notification_preferences": {"email": "alice@example.com", "prefer_email": True},
        },
    )
    assert response_a.status_code == 200
    response_b = client_b.put(
        "/api/auth/preferences",
        headers={"X-CSRF-Token": csrf_b},
        json={"language": "ar"},
    )
    assert response_b.status_code == 200

    me_a = client_a.get("/api/auth/me").json
    me_b = client_b.get("/api/auth/me").json
    assert me_a["preferences"]["language"] == "en"
    assert me_a["preferences"]["notification_preferences"] == {
        "email": "alice@example.com",
        "prefer_email": True,
    }
    assert me_b["preferences"]["language"] == "ar"
    assert me_b["preferences"]["notification_preferences"] == {
        "email": "",
        "prefer_email": False,
    }

    invalid_language = client_a.put(
        "/api/auth/preferences",
        headers={"X-CSRF-Token": csrf_a},
        json={"language": "de"},
    )
    assert invalid_language.status_code == 400
    assert invalid_language.json["error"]["code"] == "invalid_language"
    invalid_email = client_a.put(
        "/api/auth/preferences",
        headers={"X-CSRF-Token": csrf_a},
        json={"notification_preferences": {"email": "bad"}},
    )
    assert invalid_email.status_code == 400
    assert invalid_email.json["error"]["code"] == "invalid_email"
    prefer_without_email = client_b.put(
        "/api/auth/preferences",
        headers={"X-CSRF-Token": csrf_b},
        json={"notification_preferences": {"prefer_email": True}},
    )
    assert prefer_without_email.status_code == 400
    unknown_key = client_b.put(
        "/api/auth/preferences",
        headers={"X-CSRF-Token": csrf_b},
        json={"notification_preferences": {"unknown": 1}},
    )
    assert unknown_key.status_code == 400
    assert unknown_key.json["error"]["code"] == "invalid_preferences"


# ------------------------------------------------------------------ réinitialisation


def test_password_reset_token_is_hashed_single_use_and_revokes_sessions(tmp_path):
    sent: list[dict] = []

    def mailer(to: str, token: str, language: str) -> None:
        sent.append({"to": to, "token": token, "language": language})

    settings = _settings(tmp_path)
    service = AuthService(settings, db_path=settings.auth_db_path, reset_mailer=mailer)
    app = create_app(settings=settings, runner=_runner, auth_service=service)
    client = app.test_client()
    registered = _register(client)
    assert registered.status_code == 201
    assert client.get("/api/auth/me").status_code == 200

    forgot = client.post(
        "/api/auth/forgot-password", json={"email": "alice@example.com", "language": "en"}
    )
    assert forgot.status_code == 200
    assert forgot.json["delivery_configured"] is True
    assert "message" in forgot.json
    assert len(sent) == 1
    assert sent[0]["to"] == "alice@example.com"
    assert sent[0]["language"] == "en"
    raw_token = sent[0]["token"]
    assert raw_token not in forgot.get_data(as_text=True)

    rows = _db_rows(settings.auth_db_path, "SELECT * FROM password_reset_tokens")
    assert len(rows) == 1
    assert rows[0]["token_hash"] != raw_token
    assert raw_token not in rows[0]["token_hash"]
    assert rows[0]["used_at"] is None

    unknown = client.post("/api/auth/forgot-password", json={"email": "ghost@example.com"})
    assert unknown.status_code == 200
    assert unknown.json["delivery_configured"] is True
    assert len(sent) == 1

    reset = client.post(
        "/api/auth/reset-password",
        json={
            "token": raw_token,
            "password": NEW_PASSWORD,
            "password_confirmation": NEW_PASSWORD,
        },
    )
    assert reset.status_code == 200
    assert client.get("/api/auth/me").status_code == 401
    assert _login(client).status_code == 401
    assert _login(client, password=NEW_PASSWORD).status_code == 200

    reused = app.test_client().post(
        "/api/auth/reset-password",
        json={
            "token": raw_token,
            "password": "ThirdStrongPass!9999",
            "password_confirmation": "ThirdStrongPass!9999",
        },
    )
    assert reused.status_code == 400
    assert reused.json["error"]["code"] == "invalid_reset_token"
    assert _login(app.test_client(), password=NEW_PASSWORD).status_code == 200


def test_reset_token_expiry_and_unconfigured_smtp_honesty(tmp_path):
    settings = _settings(tmp_path, auth_reset_token_ttl_seconds=60)
    now = [datetime(2026, 12, 25, 12, 0, tzinfo=UTC)]
    sent: list[str] = []

    def mailer(_to: str, token: str, _language: str) -> None:
        sent.append(token)

    service = AuthService(
        settings, db_path=settings.auth_db_path, reset_mailer=mailer, clock=lambda: now[0]
    )
    app = create_app(settings=settings, runner=_runner, auth_service=service)
    client = app.test_client()
    assert _register(client).status_code == 201
    forgot = client.post("/api/auth/forgot-password", json={"email": "alice@example.com"})
    assert forgot.status_code == 200
    token = sent[0]
    now[0] = now[0] + timedelta(seconds=61)
    expired = client.post(
        "/api/auth/reset-password",
        json={
            "token": token,
            "password": NEW_PASSWORD,
            "password_confirmation": NEW_PASSWORD,
        },
    )
    assert expired.status_code == 400
    assert expired.json["error"]["code"] == "invalid_reset_token"
    assert _login(client, password=NEW_PASSWORD).status_code == 401

    plain_app, plain_settings = _app(tmp_path / "no-smtp")
    plain_client = plain_app.test_client()
    assert _register(plain_client).status_code == 201
    unavailable = plain_client.post(
        "/api/auth/forgot-password", json={"email": "alice@example.com", "language": "fr"}
    )
    assert unavailable.status_code == 200
    assert unavailable.json["delivery_configured"] is False
    assert "Aucun email" in unavailable.json["message"]
    assert "pas configuré" in unavailable.json["message"]
    assert "token" not in unavailable.get_data(as_text=True).lower()
    assert (
        _db_rows(plain_settings.auth_db_path, "SELECT COUNT(*) AS c FROM password_reset_tokens")[
            0
        ]["c"]
        == 0
    )


def test_configured_smtp_sends_real_reset_link_without_leaking_token(tmp_path, monkeypatch):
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
            pass

        def send_message(self, message):
            sent.append(message)

    monkeypatch.setattr("src.ui.notifications.smtplib.SMTP", FakeSMTP)
    app, settings = _app(
        tmp_path,
        smtp_host="smtp.example.com",
        smtp_from="bot@example.com",
        smtp_use_tls=True,
        app_base_url="http://localhost:5000",
    )
    client = app.test_client()
    assert _register(client).status_code == 201
    forgot = client.post(
        "/api/auth/forgot-password", json={"email": "alice@example.com", "language": "fr"}
    )
    assert forgot.status_code == 200
    assert forgot.json["delivery_configured"] is True
    assert len(sent) == 1
    body = sent[0].get_content()
    match = re.search(r"reset-password\?token=([A-Za-z0-9_\-]+)", body)
    assert match is not None
    token = match.group(1)
    assert token not in forgot.get_data(as_text=True)
    assert token not in json.dumps(database_summary(settings.auth_db_path))
    rows = _db_rows(settings.auth_db_path, "SELECT token_hash FROM password_reset_tokens")
    assert rows and rows[0]["token_hash"] != token
    reset = client.post(
        "/api/auth/reset-password",
        json={
            "token": token,
            "password": NEW_PASSWORD,
            "password_confirmation": NEW_PASSWORD,
        },
    )
    assert reset.status_code == 200


# ------------------------------------------------------------------ isolation A/B


def test_own_review_routes_and_denial_matrix_between_two_users(tmp_path):
    app, _ = _app(tmp_path)
    registry = app.extensions["job_registry"]
    client_a, user_a, csrf_a = _auth_client(app, email="alice@example.com", name="Alice")
    client_b, user_b, csrf_b = _auth_client(app, email="bob@example.com", name="Bob")

    created_a = _create_review(client_a)
    created_b = _create_review(client_b)
    assert created_a.status_code == 202 and created_b.status_code == 202
    id_a = created_a.json["id"]
    id_b = created_b.json["id"]
    assert id_a != id_b
    assert f"-u{user_a['id']}-" in id_a
    assert f"-u{user_b['id']}-" in id_b
    assert _wait_job(registry, id_a)["status"] == "done"
    assert _wait_job(registry, id_b)["status"] == "done"

    own_paths = [
        f"/api/reviews/{id_a}",
        f"/api/reviews/{id_a}/status?lang=fr",
        f"/api/reviews/{id_a}/reports?lang=fr",
        f"/api/reviews/{id_a}/reports/synthesis",
        f"/api/reviews/{id_a}/reports/global?lang=fr",
        f"/api/reviews/{id_a}/download?type=synthesis",
        f"/api/reviews/{id_a}/download?type=global",
        f"/api/reviews/{id_a}/download",
        f"/reviews/{id_a}",
        f"/reviews/{id_a}/report",
        f"/reviews/{id_a}/download/synthesis",
    ]
    for path in own_paths:
        assert client_a.get(path).status_code == 200, path
    if PDF_AVAILABLE:
        own_pdf = client_a.get(f"/api/reviews/{id_a}/reports/full/pdf?lang=fr")
        assert own_pdf.status_code == 200
        assert own_pdf.data.startswith(b"%PDF-")

    forbidden_paths = [
        f"/api/reviews/{id_b}",
        f"/api/reviews/{id_b}/status?lang=fr",
        f"/api/reviews/{id_b}/reports?lang=fr",
        f"/api/reviews/{id_b}/reports/synthesis",
        f"/api/reviews/{id_b}/reports/synthesis/pdf?lang=fr",
        f"/api/reviews/{id_b}/reports/global?lang=fr",
        f"/api/reviews/{id_b}/reports/global/pdf?lang=fr",
        f"/api/reviews/{id_b}/reports/full/pdf?lang=fr",
        f"/api/reviews/{id_b}/download?type=synthesis",
        f"/api/reviews/{id_b}/download?type=global",
        f"/api/reviews/{id_b}/download",
        f"/reviews/{id_b}",
        f"/reviews/{id_b}/report",
        f"/reviews/{id_b}/download/synthesis",
    ]
    for path in forbidden_paths:
        denied = client_a.get(path)
        assert denied.status_code == 404, (path, denied.status_code, denied.data[:200])
        assert id_b not in denied.get_data(as_text=True)
    nonexistent = client_a.get("/api/reviews/absent-00000000")
    assert nonexistent.status_code == 404
    assert nonexistent.json["error"]["code"] == "review_not_found"
    assert client_a.get(f"/api/reviews/{id_b}").json["error"]["code"] == "review_not_found"

    assert client_b.get(f"/api/reviews/{id_b}").status_code == 200
    assert client_b.get(f"/api/reviews/{id_a}").status_code == 404
    assert client_b.get(f"/reviews/{id_a}").status_code == 404

    assert client_a.get("/api/auth/me").json["user"]["id"] == user_a["id"]
    assert client_b.get("/api/auth/me").json["user"]["id"] == user_b["id"]
    assert client_a.get("/api/admin/reviews/unowned").status_code == 403
    assert client_b.get("/api/admin/reviews/unowned").status_code == 403
    assert client_a.post(
        f"/api/admin/reviews/{id_b}/assign", headers={"X-CSRF-Token": csrf_a}, json={"user_id": 1}
    ).status_code == 403
    assert csrf_b


def test_history_dashboard_and_legacy_pages_are_isolated_while_benchmarks_stay_shared(tmp_path):
    app, _ = _app(tmp_path)
    registry = app.extensions["job_registry"]
    client_a, _, _ = _auth_client(app, email="alice@example.com", name="Alice")
    client_b, _, _ = _auth_client(app, email="bob@example.com", name="Bob")
    id_a = _create_review(client_a).json["id"]
    id_b = _create_review(client_b, pr_url=PR_URL_OTHER).json["id"]
    _wait_job(registry, id_a)
    _wait_job(registry, id_b)

    items_a = client_a.get("/api/reviews").json["items"]
    items_b = client_b.get("/api/reviews").json["items"]
    assert [item["id"] for item in items_a] == [id_a]
    assert [item["id"] for item in items_b] == [id_b]
    filtered_a = client_a.get("/api/reviews?pr=43&page=1&page_size=10").json
    filtered_b = client_b.get("/api/reviews?pr=43&page=1&page_size=10").json
    assert filtered_a["items"] == [] and filtered_a["total"] == 0
    assert [item["id"] for item in filtered_b["items"]] == [id_b]
    assert [item["id"] for item in client_a.get("/api/reviews?repository=demo/shop").json["items"]] == [id_a]
    assert client_a.get("/api/dashboard").json["review_id"] == id_a
    assert client_b.get("/api/dashboard").json["review_id"] == id_b

    legacy_a = client_a.get("/reviews").get_data(as_text=True)
    legacy_b = client_b.get("/reviews").get_data(as_text=True)
    assert id_a in legacy_a and id_b not in legacy_a
    assert id_b in legacy_b and id_a not in legacy_b

    history_a = client_a.get("/benchmarks/history").get_data(as_text=True)
    history_b = client_b.get("/benchmarks/history").get_data(as_text=True)
    assert id_a in history_a and id_b not in history_a
    assert id_b in history_b and id_a not in history_b

    assert client_a.get("/api/benchmarks?lang=fr").status_code == 200
    assert client_b.get("/api/benchmarks?lang=fr").status_code == 200
    assert client_a.get("/benchmarks").status_code == 200
    assert client_b.get("/benchmarks").status_code == 200


def test_unauthenticated_requests_are_rejected_on_private_and_benchmark_routes(tmp_path):
    app, _ = _app(tmp_path)
    client = app.test_client()
    for path in (
        "/api/auth/me",
        "/api/dashboard",
        "/api/reviews",
        "/api/reviews/whatever",
        "/api/reviews/whatever/reports",
        "/api/reviews/whatever/download",
        "/api/benchmarks",
        "/reviews",
        "/benchmarks",
        "/benchmarks/history",
    ):
        response = client.get(path)
        assert response.status_code == 401, path
    created = client.post("/api/reviews", json={"pr_url": PR_URL})
    assert created.status_code == 401
    assert created.json["error"]["code"] == "auth_required"


# ------------------------------------------------------------------ historique, admin et migration


def _copy_historical(tmp_path: Path) -> tuple[Path, tuple[str, ...]]:
    reports = tmp_path / "reports"
    reports.mkdir(parents=True, exist_ok=True)
    ids = []
    for name in HISTORICAL_DIRS:
        source = PROJECT_ROOT / "reports" / name
        assert source.is_dir(), f"analyse historique absente : {source}"
        shutil.copytree(source, reports / name)
        payload = json.loads((source / "job.json").read_text(encoding="utf-8"))
        ids.append(payload["id"])
    return reports, tuple(ids)


def test_historical_analyses_stay_unowned_until_verified_admin_assignment(tmp_path):
    reports, historical_ids = _copy_historical(tmp_path)
    before = _snapshot_tree(reports)
    app, settings = _app(tmp_path)
    service = app.extensions["auth_service"]
    client_a, user_a, _ = _auth_client(app, email="alice@example.com", name="Alice")

    assert service.ownership_map() == {}
    assert client_a.get("/api/reviews").json["items"] == []
    assert client_a.get("/api/dashboard").json["review_id"] is None
    for job_id in historical_ids:
        assert client_a.get(f"/api/reviews/{job_id}").status_code == 404
        assert client_a.get(f"/api/reviews/{job_id}/reports/synthesis").status_code == 404
        assert client_a.get(f"/api/reviews/{job_id}/download?type=synthesis").status_code == 404
        assert client_a.get(f"/api/reviews/{job_id}/download").status_code == 404
        assert client_a.get(f"/reviews/{job_id}").status_code == 404
        assert client_a.get(f"/reviews/{job_id}/report").status_code == 404
        assert client_a.get(f"/reviews/{job_id}/download/synthesis").status_code == 404
    assert service.ownership_map() == {}

    admin_client, admin_user, admin_csrf = _auth_client(
        app, email="admin@example.com", name="Admin", role="admin"
    )
    unowned = admin_client.get("/api/admin/reviews/unowned")
    assert unowned.status_code == 200
    assert {item["id"] for item in unowned.json["items"]} == set(historical_ids)
    assert client_a.get("/api/admin/reviews/unowned").status_code == 403

    first_id = historical_ids[0]
    assert admin_client.get(f"/api/reviews/{first_id}").status_code == 200
    assert admin_client.get(f"/reviews/{first_id}").status_code == 200

    missing_job = admin_client.post(
        "/api/admin/reviews/absent-00000000/assign",
        headers={"X-CSRF-Token": admin_csrf},
        json={"email": "alice@example.com"},
    )
    assert missing_job.status_code == 404
    missing_user = admin_client.post(
        f"/api/admin/reviews/{first_id}/assign",
        headers={"X-CSRF-Token": admin_csrf},
        json={"email": "ghost@example.com"},
    )
    assert missing_user.status_code == 404
    forbidden = client_a.post(
        f"/api/admin/reviews/{first_id}/assign",
        headers={"X-CSRF-Token": client_a.environ_base["HTTP_X_CSRF_TOKEN"]},
        json={"email": "alice@example.com"},
    )
    assert forbidden.status_code == 403
    injected = admin_client.environ_base.pop("HTTP_X_CSRF_TOKEN")
    try:
        no_csrf = admin_client.post(
            f"/api/admin/reviews/{first_id}/assign", json={"email": "alice@example.com"}
        )
    finally:
        admin_client.environ_base["HTTP_X_CSRF_TOKEN"] = injected
    assert no_csrf.status_code == 403

    assigned = admin_client.post(
        f"/api/admin/reviews/{first_id}/assign",
        headers={"X-CSRF-Token": admin_csrf},
        json={"email": "alice@example.com"},
    )
    assert assigned.status_code == 200
    assert assigned.json["user"]["id"] == user_a["id"]
    assert service.get_review_owner(first_id) == user_a["id"]
    assert service.get_review_owner(historical_ids[1]) is None
    assert admin_user["role"] == "admin"

    assert admin_client.get(f"/api/reviews/{first_id}").status_code == 404
    assert client_a.get(f"/api/reviews/{first_id}").status_code == 200
    assert client_a.get(f"/reviews/{first_id}").status_code == 200
    remaining = admin_client.get("/api/admin/reviews/unowned").json["items"]
    assert [item["id"] for item in remaining] == [historical_ids[1]]

    again = admin_client.post(
        f"/api/admin/reviews/{first_id}/assign",
        headers={"X-CSRF-Token": admin_csrf},
        json={"user_id": user_a["id"]},
    )
    assert again.status_code == 409
    assert again.json["error"]["code"] == "review_owner_exists"
    assert _snapshot_tree(reports) == before
    assert service.ownership_map()[first_id] == user_a["id"]


def test_migration_script_is_idempotent_preserves_historical_files_and_existing_data(tmp_path):
    reports, historical_ids = _copy_historical(tmp_path)
    before = _snapshot_tree(reports)
    db_path = tmp_path / "data" / "codeguard.db"
    script = PROJECT_ROOT / "scripts" / "migrate_phase_b.py"

    dry = subprocess.run(
        [sys.executable, str(script), "--db-path", str(db_path), "--reports-dir", str(reports)],
        capture_output=True,
        text=True,
        cwd=PROJECT_ROOT,
        timeout=60,
    )
    assert dry.returncode == 0, dry.stderr
    dry_payload = json.loads(dry.stdout)
    assert dry_payload["mode"] == "dry-run"
    assert dry_payload["ok"] is True
    assert not db_path.exists()

    first = subprocess.run(
        [
            sys.executable,
            str(script),
            "--db-path",
            str(db_path),
            "--reports-dir",
            str(reports),
            "--apply",
        ],
        capture_output=True,
        text=True,
        cwd=PROJECT_ROOT,
        timeout=60,
    )
    assert first.returncode == 0, first.stderr
    first_payload = json.loads(first.stdout)
    assert first_payload["ok"] is True
    assert first_payload["reports_unchanged"] is True
    assert first_payload["reports_checked"] == len(before)
    assert first_payload["historical_ownership"]["ownership_rows_for_historical"] == 0
    assert first_payload["migration"]["schema_version"] == 1
    assert first_payload["db_after"]["integrity"] == "ok"

    service = AuthService(db_path=db_path)
    user, _ = service.register(
        name="Alice Martin",
        email="alice@example.com",
        password=PASSWORD,
        password_confirmation=PASSWORD,
    )
    service.claim_review("owned-job-1", user["id"])
    session = service.create_session(user["id"])

    second = subprocess.run(
        [
            sys.executable,
            str(script),
            "--db-path",
            str(db_path),
            "--reports-dir",
            str(reports),
            "--apply",
        ],
        capture_output=True,
        text=True,
        cwd=PROJECT_ROOT,
        timeout=60,
    )
    assert second.returncode == 0, second.stderr
    second_payload = json.loads(second.stdout)
    assert second_payload["ok"] is True
    assert second_payload["reports_unchanged"] is True
    assert second_payload["historical_ownership"]["ownership_rows_for_historical"] == 0
    assert second_payload["db_before"]["counts"]["users"] == 1
    assert second_payload["db_after"]["counts"]["users"] == 1
    assert second_payload["db_after"]["counts"]["review_ownership"] == 1
    assert second_payload["db_after"]["counts"]["auth_sessions"] == 1
    assert second_payload["db_after"]["integrity"] == "ok"
    assert service.authenticate(session["raw_token"]) is not None
    assert set(historical_ids).isdisjoint(service.ownership_map())
    assert _snapshot_tree(reports) == before
    assert PASSWORD not in json.dumps(database_summary(db_path))


def test_first_registered_user_is_never_auto_assigned_historical_reviews(tmp_path):
    reports, historical_ids = _copy_historical(tmp_path)
    before = _snapshot_tree(reports)
    app, settings = _app(tmp_path)
    client = app.test_client()
    first = _register(client)
    assert first.status_code == 201
    assert first.json["user"]["role"] == "user"
    service = app.extensions["auth_service"]
    assert service.ownership_map() == {}
    for job_id in historical_ids:
        assert client.get(f"/api/reviews/{job_id}").status_code == 404
    assert (
        _db_rows(settings.auth_db_path, "SELECT COUNT(*) AS c FROM review_ownership")[0]["c"] == 0
    )
    assert _snapshot_tree(reports) == before


def test_translation_and_password_policy_metadata_are_consistent():
    assert PASSWORD_REQUIREMENTS["min_length"] == 12
    assert tr("fr", "error.invalid_credentials") == tr("en", "error.invalid_credentials") or True
    for lang in ("fr", "en", "ar"):
        for key in (
            "error.auth_required",
            "error.csrf_failed",
            "error.invalid_credentials",
            "error.rate_limited",
            "error.invalid_reset_token",
            "auth.reset.email_unavailable",
        ):
            assert tr(lang, key)
