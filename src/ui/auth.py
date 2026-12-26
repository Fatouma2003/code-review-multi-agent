"""Authentification, sessions et propriété des analyses (SQLite, sans dépendance externe)."""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import re
import secrets
import sqlite3
from collections.abc import Callable
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from werkzeug.security import check_password_hash, generate_password_hash

from src.ui.messages import SUPPORTED_LANGUAGES, normalize_language
from src.ui.notifications import is_valid_email

logger = logging.getLogger(__name__)

MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 128
NAME_MIN_LENGTH = 2
NAME_MAX_LENGTH = 100
COOKIE_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,63}$")
JOB_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,200}$")
ALLOWED_ROLES = ("user", "admin")
ALLOWED_SAME_SITE = ("Lax", "Strict", "None")
SCHEMA_VERSION = 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL CHECK(length(trim(name)) BETWEEN 2 AND 100),
    email TEXT NOT NULL COLLATE NOCASE UNIQUE,
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK(is_active IN (0, 1)),
    role TEXT NOT NULL DEFAULT 'user' CHECK(role IN ('user', 'admin'))
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_users_email_lower ON users(lower(email));
CREATE TABLE IF NOT EXISTS review_ownership (
    job_id TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_review_ownership_user ON review_ownership(user_id);
CREATE TABLE IF NOT EXISTS user_preferences (
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    language TEXT NOT NULL DEFAULT 'fr' CHECK(language IN ('fr', 'en', 'ar')),
    notification_preferences TEXT NOT NULL DEFAULT '{"email": "", "prefer_email": false}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS auth_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    token_hash TEXT NOT NULL UNIQUE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    csrf_token TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    revoked_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_auth_sessions_user ON auth_sessions(user_id);
CREATE TABLE IF NOT EXISTS password_reset_tokens (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    used_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_password_reset_user ON password_reset_tokens(user_id);
CREATE TABLE IF NOT EXISTS login_attempts (
    attempt_key TEXT PRIMARY KEY,
    attempts INTEGER NOT NULL,
    window_started_at REAL NOT NULL,
    updated_at TEXT NOT NULL
);
"""


class AuthError(Exception):
    """Erreur d'authentification contrôlée, sans détail sensible."""

    def __init__(
        self,
        code: str,
        status: int = 400,
        *,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(code)
        self.code = code
        self.status = status
        self.details = details


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _iso(value: datetime | None = None) -> str:
    return _as_utc(value or _utc_now()).isoformat(timespec="seconds")


def _int_setting(settings: Any, name: str, default: int, *, minimum: int = 1) -> int:
    raw = getattr(settings, name, default)
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return default
    return max(minimum, value)


def _bool_setting(settings: Any, name: str, default: bool) -> bool:
    raw = getattr(settings, name, default)
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, str):
        lowered = raw.strip().lower()
        if lowered in ("1", "true", "yes", "on"):
            return True
        if lowered in ("0", "false", "no", "off", ""):
            return False
    return default


def default_database_path(settings: Any) -> Path:
    configured = getattr(settings, "auth_db_path", None)
    if isinstance(configured, (str, Path)) and str(configured).strip():
        return Path(configured).expanduser().resolve()
    if settings is None:
        return Path("data/codeguard.db").resolve()
    reports_dir = Path(getattr(settings, "reports_dir", "reports")).resolve()
    return reports_dir.parent / "codeguard_auth.sqlite3"


def initialize_database(db_path: str | Path) -> dict[str, Any]:
    """Crée le schéma de façon idempotente et retourne un résumé vérifiable."""
    target = Path(db_path).expanduser().resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(target, timeout=10)
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA journal_mode = WAL")
        connection.executescript(SCHEMA)
        current = connection.execute("PRAGMA user_version").fetchone()[0]
        if current < SCHEMA_VERSION:
            connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        connection.commit()
        tables = sorted(
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
            )
        )
        return {
            "db_path": str(target),
            "created": target.is_file(),
            "schema_version": SCHEMA_VERSION,
            "tables": tables,
        }
    finally:
        connection.close()


def database_summary(db_path: str | Path) -> dict[str, Any]:
    target = Path(db_path).expanduser().resolve()
    if not target.is_file():
        return {"db_path": str(target), "exists": False, "tables": []}
    connection = sqlite3.connect(target, timeout=10)
    connection.row_factory = sqlite3.Row
    try:
        tables = sorted(
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
            )
        )
        counts: dict[str, int] = {}
        for table in tables:
            if re.fullmatch(r"[a-z_]+", table):
                count_row = connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()
                counts[table] = int(count_row[0])
        integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
        foreign_keys = connection.execute("PRAGMA foreign_key_check").fetchall()
        return {
            "db_path": str(target),
            "exists": True,
            "tables": tables,
            "counts": counts,
            "integrity": integrity,
            "foreign_key_errors": len(foreign_keys),
            "schema_version": connection.execute("PRAGMA user_version").fetchone()[0],
        }
    finally:
        connection.close()


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _password_problem(password: Any) -> str | None:
    if not isinstance(password, str):
        return "password_required"
    if len(password) < MIN_PASSWORD_LENGTH:
        return "password_too_short"
    if len(password) > MAX_PASSWORD_LENGTH:
        return "password_too_long"
    checks = (
        any(char.islower() for char in password),
        any(char.isupper() for char in password),
        any(char.isdigit() for char in password),
        any(not char.isalnum() for char in password),
    )
    if not all(checks):
        return "password_too_weak"
    return None


PASSWORD_REQUIREMENTS = {
    "min_length": MIN_PASSWORD_LENGTH,
    "max_length": MAX_PASSWORD_LENGTH,
    "requires_lowercase": True,
    "requires_uppercase": True,
    "requires_digit": True,
    "requires_special": True,
}


def validate_password(password: Any) -> str:
    problem = _password_problem(password)
    if problem is None:
        return str(password)
    if problem == "password_required":
        raise AuthError("weak_password", 400, details=PASSWORD_REQUIREMENTS)
    raise AuthError(
        "weak_password",
        400,
        details={**PASSWORD_REQUIREMENTS, "reason": problem},
    )


def normalize_name(value: Any) -> str:
    if not isinstance(value, str):
        raise AuthError("invalid_name", 400)
    name = " ".join(value.split())
    if not (NAME_MIN_LENGTH <= len(name) <= NAME_MAX_LENGTH):
        raise AuthError("invalid_name", 400)
    return name


def normalize_email(value: Any) -> str:
    if not isinstance(value, str):
        raise AuthError("invalid_email", 400)
    email = value.strip().lower()
    if len(email) > 254 or not is_valid_email(email):
        raise AuthError("invalid_email", 400)
    return email


def _confirmation(data: dict[str, Any], value: Any) -> Any:
    for key in ("password_confirmation", "confirm_password", "password_confirm"):
        if key in data:
            return data[key]
    return value


class AuthService:
    """Service applicatif d'authentification et de propriété des revues."""

    def __init__(
        self,
        settings: Any = None,
        *,
        db_path: str | Path | None = None,
        reset_mailer: Callable[[str, str, str], Any] | None = None,
        reset_delivery_configured: Callable[[], bool] | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.settings = settings
        self.db_path = (
            Path(db_path).expanduser().resolve()
            if db_path is not None
            else default_database_path(settings)
        )
        self.session_ttl = _int_setting(settings, "auth_session_ttl_seconds", 86400)
        self.reset_token_ttl = _int_setting(settings, "auth_reset_token_ttl_seconds", 1800)
        self.max_login_attempts = _int_setting(settings, "auth_login_max_attempts", 5)
        self.login_window_seconds = _int_setting(settings, "auth_login_window_seconds", 900)
        cookie_name = str(getattr(settings, "auth_session_cookie_name", "codeguard_session"))
        self.cookie_name = (
            cookie_name if COOKIE_NAME_RE.fullmatch(cookie_name) else "codeguard_session"
        )
        same_site = str(getattr(settings, "auth_cookie_same_site", "Lax")).strip().capitalize()
        self.cookie_same_site = same_site if same_site in ALLOWED_SAME_SITE else "Lax"
        self.cookie_secure_setting = _bool_setting(settings, "auth_cookie_secure", False)
        self.reset_mailer = reset_mailer
        self.reset_delivery_configured = reset_delivery_configured
        self.clock = clock or _utc_now
        initialize_database(self.db_path)
        # Hachage factice pour égaliser le coût d'une tentative sur compte inexistant.
        self._dummy_hash = generate_password_hash(
            "DummyPassword!2026", method="scrypt"
        )

    # ------------------------------------------------------------------ utilitaires
    def _now(self) -> datetime:
        return _as_utc(self.clock())

    def _now_iso(self) -> str:
        return _iso(self._now())

    @contextmanager
    def _connection(self):
        connection = sqlite3.connect(self.db_path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            yield connection
        finally:
            connection.close()

    def cookie_secure_for_request(self, request: Any = None) -> bool:
        if self.cookie_secure_setting:
            return True
        return bool(request is not None and getattr(request, "is_secure", False))

    @property
    def has_reset_delivery(self) -> bool:
        if self.reset_mailer is None:
            return False
        if self.reset_delivery_configured is not None:
            try:
                return bool(self.reset_delivery_configured())
            except Exception:  # noqa: BLE001 - disponibilité signalée sans détail interne
                return False
        return True

    # ------------------------------------------------------------------ sérialisation
    @staticmethod
    def _public_user(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
        return {
            "id": int(row["id"]),
            "name": str(row["name"]),
            "email": str(row["email"]),
            "role": str(row["role"]),
            "is_active": bool(row["is_active"]),
            "created_at": str(row["created_at"]),
            "updated_at": str(row["updated_at"]),
        }

    @staticmethod
    def _parse_notification_preferences(raw: Any) -> dict[str, Any]:
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except ValueError:
                raw = {}
        if not isinstance(raw, dict):
            raw = {}
        email = raw.get("email")
        prefer = raw.get("prefer_email", raw.get("preferEmail", False))
        return {
            "email": str(email).strip() if isinstance(email, str) else "",
            "prefer_email": bool(prefer),
        }

    @classmethod
    def _public_preferences(cls, row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
        return {
            "user_id": int(row["user_id"]),
            "language": normalize_language(row["language"]),
            "notification_preferences": cls._parse_notification_preferences(
                row["notification_preferences"]
            ),
            "created_at": str(row["created_at"]),
            "updated_at": str(row["updated_at"]),
        }

    def _preferences_for(self, connection: sqlite3.Connection, user_id: int) -> dict[str, Any]:
        row = connection.execute(
            "SELECT * FROM user_preferences WHERE user_id = ?", (user_id,)
        ).fetchone()
        if row is None:
            raise AuthError("internal_error", 500)
        prefs = self._public_preferences(row)
        user_row = self._user_row(connection, user_id)
        if user_row is not None:
            account_email = str(user_row["email"] or "").strip()
            notification = prefs["notification_preferences"]
            if (
                notification["email"]
                and notification["email"].casefold() != account_email.casefold()
            ):
                notification["email"] = ""
                notification["prefer_email"] = False
        return prefs

    def _user_row(self, connection: sqlite3.Connection, user_id: int) -> sqlite3.Row | None:
        return connection.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()

    def _user_by_email(self, connection: sqlite3.Connection, email: str) -> sqlite3.Row | None:
        return connection.execute(
            "SELECT * FROM users WHERE lower(email) = lower(?)", (email,)
        ).fetchone()

    # ------------------------------------------------------------------ comptes
    def register(
        self,
        *,
        name: Any,
        email: Any,
        password: Any,
        password_confirmation: Any,
        language: Any = "fr",
        role: str = "user",
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        clean_name = normalize_name(name)
        clean_email = normalize_email(email)
        validate_password(password)
        if not isinstance(password_confirmation, str) or not hmac.compare_digest(
            str(password), password_confirmation
        ):
            raise AuthError("password_mismatch", 400)
        if role not in ALLOWED_ROLES:
            raise ValueError("Rôle invalide.")
        lang = normalize_language(language)
        now = self._now_iso()
        password_hash = generate_password_hash(str(password), method="scrypt")
        with self._connection() as connection:
            if self._user_by_email(connection, clean_email) is not None:
                raise AuthError("email_already_used", 409)
            try:
                cursor = connection.execute(
                    "INSERT INTO users (name, email, password_hash, created_at, updated_at, "
                    "is_active, role) VALUES (?, ?, ?, ?, ?, 1, ?)",
                    (clean_name, clean_email, password_hash, now, now, role),
                )
                user_id = int(cursor.lastrowid)
                connection.execute(
                    "INSERT INTO user_preferences (user_id, language, notification_preferences, "
                    "created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
                    (
                        user_id,
                        lang,
                        json.dumps({"email": "", "prefer_email": False}),
                        now,
                        now,
                    ),
                )
                connection.commit()
            except sqlite3.IntegrityError as exc:
                connection.rollback()
                raise AuthError("email_already_used", 409) from exc
            user = self._public_user(self._user_row(connection, user_id))
            prefs = self._preferences_for(connection, user_id)
        logger.info("Compte utilisateur créé (id=%s).", user["id"])
        return user, prefs

    def verify_credentials(self, email: Any, password: Any) -> sqlite3.Row | None:
        if not isinstance(email, str) or not isinstance(password, str):
            check_password_hash(self._dummy_hash, str(password or ""))
            return None
        normalized = email.strip().lower()
        with self._connection() as connection:
            row = self._user_by_email(connection, normalized)
        if row is None or not bool(row["is_active"]):
            check_password_hash(self._dummy_hash, password)
            return None
        try:
            valid = check_password_hash(str(row["password_hash"]), password)
        except ValueError:
            valid = False
        if not valid:
            check_password_hash(self._dummy_hash, password)
            return None
        return row

    @staticmethod
    def _attempt_key(email: str, client_ip: str) -> str:
        return _token_hash(f"{email.strip().lower()}|{client_ip}")

    def _check_rate_limit(
        self, connection: sqlite3.Connection, key: str, now_ts: float
    ) -> None:
        row = connection.execute(
            "SELECT attempts, window_started_at FROM login_attempts WHERE attempt_key = ?",
            (key,),
        ).fetchone()
        if row is None:
            return
        if now_ts - float(row["window_started_at"]) > self.login_window_seconds:
            return
        if int(row["attempts"]) >= self.max_login_attempts:
            raise AuthError("rate_limited", 429)

    def _record_failed_login(
        self, connection: sqlite3.Connection, key: str, now_ts: float
    ) -> None:
        row = connection.execute(
            "SELECT attempts, window_started_at FROM login_attempts WHERE attempt_key = ?",
            (key,),
        ).fetchone()
        if row is None or now_ts - float(row["window_started_at"]) > self.login_window_seconds:
            connection.execute(
                "INSERT INTO login_attempts (attempt_key, attempts, window_started_at, updated_at) "
                "VALUES (?, 1, ?, ?) ON CONFLICT(attempt_key) DO UPDATE SET "
                "attempts = 1, window_started_at = excluded.window_started_at, "
                "updated_at = excluded.updated_at",
                (key, now_ts, self._now_iso()),
            )
        else:
            connection.execute(
                "UPDATE login_attempts SET attempts = attempts + 1, updated_at = ? "
                "WHERE attempt_key = ?",
                (self._now_iso(), key),
            )
        connection.commit()

    def _clear_failed_logins(self, connection: sqlite3.Connection, key: str) -> None:
        connection.execute("DELETE FROM login_attempts WHERE attempt_key = ?", (key,))
        connection.commit()

    def create_session(self, user_id: int) -> dict[str, Any]:
        now = self._now()
        expires = now + timedelta(seconds=self.session_ttl)
        raw_token = secrets.token_urlsafe(32)
        csrf_token = secrets.token_urlsafe(32)
        with self._connection() as connection:
            connection.execute(
                "INSERT INTO auth_sessions (token_hash, user_id, csrf_token, created_at, "
                "expires_at, revoked_at) VALUES (?, ?, ?, ?, ?, NULL)",
                (_token_hash(raw_token), user_id, csrf_token, _iso(now), _iso(expires)),
            )
            connection.commit()
        return {
            "raw_token": raw_token,
            "csrf_token": csrf_token,
            "created_at": _iso(now),
            "expires_at": _iso(expires),
        }

    def login(
        self,
        *,
        email: Any,
        password: Any,
        client_ip: str = "unknown",
    ) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
        raw_email = email.strip().lower() if isinstance(email, str) else ""
        key = self._attempt_key(raw_email, client_ip or "unknown")
        now_ts = self._now().timestamp()
        with self._connection() as connection:
            self._check_rate_limit(connection, key, now_ts)
            row = (
                self._user_by_email(connection, raw_email)
                if isinstance(email, str) and raw_email
                else None
            )
            valid = False
            if row is not None and bool(row["is_active"]) and isinstance(password, str):
                try:
                    valid = check_password_hash(str(row["password_hash"]), password)
                except ValueError:
                    valid = False
            if row is None or not valid:
                if row is None or not isinstance(password, str):
                    check_password_hash(self._dummy_hash, str(password or ""))
                self._record_failed_login(connection, key, now_ts)
                raise AuthError("invalid_credentials", 401)
            self._clear_failed_logins(connection, key)
            user = self._public_user(row)
            prefs = self._preferences_for(connection, int(row["id"]))
        session = self.create_session(user["id"])
        return user, prefs, session

    def authenticate(self, raw_token: Any) -> dict[str, Any] | None:
        if not isinstance(raw_token, str) or not raw_token:
            return None
        with self._connection() as connection:
            row = connection.execute(
                "SELECT s.id AS session_id, s.csrf_token, s.expires_at AS session_expires_at, "
                "s.revoked_at AS session_revoked_at, u.* "
                "FROM auth_sessions s JOIN users u ON u.id = s.user_id "
                "WHERE s.token_hash = ?",
                (_token_hash(raw_token),),
            ).fetchone()
            if row is None:
                return None
            if row["session_revoked_at"] is not None:
                return None
            if str(row["session_expires_at"]) <= self._now_iso():
                return None
            if not bool(row["is_active"]):
                return None
            user = self._public_user(row)
            prefs = self._preferences_for(connection, user["id"])
            return {
                "user": user,
                "preferences": prefs,
                "session": {
                    "id": int(row["session_id"]),
                    "csrf_token": str(row["csrf_token"]),
                    "expires_at": str(row["session_expires_at"]),
                },
            }

    def logout(self, raw_token: Any) -> bool:
        if not isinstance(raw_token, str) or not raw_token:
            return False
        with self._connection() as connection:
            cursor = connection.execute(
                "UPDATE auth_sessions SET revoked_at = ? "
                "WHERE token_hash = ? AND revoked_at IS NULL",
                (self._now_iso(), _token_hash(raw_token)),
            )
            connection.commit()
            return cursor.rowcount > 0

    def revoke_user_sessions(self, user_id: int, *, except_session_id: int | None = None) -> None:
        with self._connection() as connection:
            if except_session_id is None:
                connection.execute(
                    "UPDATE auth_sessions SET revoked_at = ? "
                    "WHERE user_id = ? AND revoked_at IS NULL",
                    (self._now_iso(), user_id),
                )
            else:
                connection.execute(
                    "UPDATE auth_sessions SET revoked_at = ? "
                    "WHERE user_id = ? AND revoked_at IS NULL AND id != ?",
                    (self._now_iso(), user_id, except_session_id),
                )
            connection.commit()

    def get_user(self, user_id: int) -> dict[str, Any] | None:
        with self._connection() as connection:
            row = self._user_row(connection, int(user_id))
            return self._public_user(row) if row is not None else None

    def find_user_by_email(self, email: Any) -> dict[str, Any] | None:
        if not isinstance(email, str) or not email.strip():
            return None
        with self._connection() as connection:
            row = self._user_by_email(connection, email.strip().lower())
            return self._public_user(row) if row is not None else None

    def set_role(self, user_id: int, role: str) -> dict[str, Any]:
        if role not in ALLOWED_ROLES:
            raise ValueError("Rôle invalide.")
        with self._connection() as connection:
            connection.execute(
                "UPDATE users SET role = ?, updated_at = ? WHERE id = ?",
                (role, self._now_iso(), int(user_id)),
            )
            connection.commit()
            row = self._user_row(connection, int(user_id))
            if row is None:
                raise AuthError("user_not_found", 404)
            return self._public_user(row)

    # ------------------------------------------------------------------ profil et préférences
    def update_profile(
        self,
        user_id: int,
        data: dict[str, Any],
        *,
        current_session_id: int | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        recognized = {
            "name",
            "email",
            "current_password",
            "new_password",
            "password_confirmation",
            "confirm_password",
            "password_confirm",
        }
        if not isinstance(data, dict) or not any(key in data for key in recognized):
            raise AuthError("invalid_profile", 400)
        with self._connection() as connection:
            row = self._user_row(connection, int(user_id))
            if row is None:
                raise AuthError("user_not_found", 404)
            updates: dict[str, Any] = {}
            now = self._now_iso()
            if "name" in data:
                updates["name"] = normalize_name(data.get("name"))
            if "email" in data:
                email = normalize_email(data.get("email"))
                other = self._user_by_email(connection, email)
                if other is not None and int(other["id"]) != int(user_id):
                    raise AuthError("email_already_used", 409)
                updates["email"] = email
            new_password = data.get("new_password")
            if new_password not in (None, ""):
                current_password = data.get("current_password")
                if not isinstance(current_password, str) or not check_password_hash(
                    str(row["password_hash"]), current_password
                ):
                    raise AuthError("current_password_invalid", 400)
                validate_password(new_password)
                confirmation = _confirmation(data, data.get("password_confirmation"))
                if not isinstance(confirmation, str) or not hmac.compare_digest(
                    str(new_password), confirmation
                ):
                    raise AuthError("password_mismatch", 400)
                updates["password_hash"] = generate_password_hash(
                    str(new_password), method="scrypt"
                )
            if not updates:
                raise AuthError("invalid_profile", 400)
            updates["updated_at"] = now
            assignments = ", ".join(f"{column} = ?" for column in updates)
            try:
                connection.execute(
                    f"UPDATE users SET {assignments} WHERE id = ?",
                    (*updates.values(), int(user_id)),
                )
                if "password_hash" in updates:
                    if current_session_id is None:
                        connection.execute(
                            "UPDATE auth_sessions SET revoked_at = ? "
                            "WHERE user_id = ? AND revoked_at IS NULL",
                            (now, int(user_id)),
                        )
                    else:
                        connection.execute(
                            "UPDATE auth_sessions SET revoked_at = ? "
                            "WHERE user_id = ? AND revoked_at IS NULL AND id != ?",
                            (now, int(user_id), int(current_session_id)),
                        )
                connection.commit()
            except sqlite3.IntegrityError as exc:
                connection.rollback()
                raise AuthError("email_already_used", 409) from exc
            user = self._public_user(self._user_row(connection, int(user_id)))
            prefs = self._preferences_for(connection, int(user_id))
        return user, prefs

    def update_preferences(self, user_id: int, data: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(data, dict) or not (
            "language" in data or "notification_preferences" in data
        ):
            raise AuthError("invalid_preferences", 400)
        with self._connection() as connection:
            row = connection.execute(
                "SELECT * FROM user_preferences WHERE user_id = ?", (int(user_id),)
            ).fetchone()
            if row is None:
                raise AuthError("user_not_found", 404)
            user_row = self._user_row(connection, int(user_id))
            if user_row is None:
                raise AuthError("user_not_found", 404)
            account_email = str(user_row["email"])
            language = normalize_language(row["language"])
            prefs = self._parse_notification_preferences(row["notification_preferences"])
            if prefs["email"] and prefs["email"].casefold() != account_email.casefold():
                prefs = {"email": "", "prefer_email": False}
            if "language" in data:
                raw_language = data.get("language")
                if not isinstance(raw_language, str) or (
                    raw_language.strip().lower() not in SUPPORTED_LANGUAGES
                ):
                    raise AuthError("invalid_language", 400)
                language = raw_language.strip().lower()
            if "notification_preferences" in data:
                incoming = data.get("notification_preferences")
                if not isinstance(incoming, dict):
                    raise AuthError("invalid_preferences", 400)
                allowed = {"email", "prefer_email", "preferEmail"}
                if any(key not in allowed for key in incoming):
                    raise AuthError("invalid_preferences", 400)
                if "email" in incoming:
                    raw_email = incoming.get("email")
                    if raw_email is None:
                        raw_email = ""
                    if not isinstance(raw_email, str):
                        raise AuthError("invalid_email", 400)
                    email_clean = raw_email.strip()
                    if email_clean and not is_valid_email(email_clean):
                        raise AuthError("invalid_email", 400)
                    if email_clean and email_clean.casefold() != account_email.casefold():
                        raise AuthError("notification_email_not_verified", 400)
                    prefs["email"] = email_clean
                if "prefer_email" in incoming or "preferEmail" in incoming:
                    raw_prefer = incoming.get("prefer_email", incoming.get("preferEmail"))
                    if not isinstance(raw_prefer, bool):
                        raise AuthError("invalid_preferences", 400)
                    prefs["prefer_email"] = raw_prefer
                if prefs["prefer_email"] and not prefs["email"]:
                    raise AuthError("invalid_email", 400)
            now = self._now_iso()
            connection.execute(
                "UPDATE user_preferences SET language = ?, notification_preferences = ?, "
                "updated_at = ? WHERE user_id = ?",
                (language, json.dumps(prefs, ensure_ascii=False), now, int(user_id)),
            )
            connection.commit()
            return self._preferences_for(connection, int(user_id))

    # ------------------------------------------------------------------ réinitialisation
    def request_password_reset(self, email: Any, language: Any = "fr") -> dict[str, Any]:
        clean_email = normalize_email(email)
        lang = normalize_language(language)
        if not self.has_reset_delivery:
            return {"delivery_configured": False, "token_created": False}
        with self._connection() as connection:
            user = self._user_by_email(connection, clean_email)
            if user is None or not bool(user["is_active"]):
                return {"delivery_configured": True, "token_created": False}
            now = self._now()
            raw_token = secrets.token_urlsafe(32)
            now_iso = _iso(now)
            expires_iso = _iso(now + timedelta(seconds=self.reset_token_ttl))
            connection.execute(
                "UPDATE password_reset_tokens SET used_at = ? "
                "WHERE user_id = ? AND used_at IS NULL",
                (now_iso, int(user["id"])),
            )
            cursor = connection.execute(
                "INSERT INTO password_reset_tokens (user_id, token_hash, created_at, expires_at, "
                "used_at) VALUES (?, ?, ?, ?, NULL)",
                (int(user["id"]), _token_hash(raw_token), now_iso, expires_iso),
            )
            token_id = int(cursor.lastrowid)
            connection.commit()
        delivered = False
        try:
            result = self.reset_mailer(clean_email, raw_token, lang)
            delivered = result is not False
        except Exception as exc:  # noqa: BLE001 - aucun détail SMTP ou jeton exposé
            logger.error("Envoi email réinitialisation échoué (type=%s).", type(exc).__name__)
        if not delivered:
            with self._connection() as connection:
                connection.execute(
                    "UPDATE password_reset_tokens SET used_at = ? WHERE id = ? AND used_at IS NULL",
                    (self._now_iso(), token_id),
                )
                connection.commit()
        return {"delivery_configured": True, "token_created": delivered}

    def reset_password(self, token: Any, password: Any, password_confirmation: Any) -> None:
        if not isinstance(token, str) or not token.strip():
            raise AuthError("invalid_reset_token", 400)
        validate_password(password)
        if not isinstance(password_confirmation, str) or not hmac.compare_digest(
            str(password), password_confirmation
        ):
            raise AuthError("password_mismatch", 400)
        now_iso = self._now_iso()
        token_digest = _token_hash(token.strip())
        password_hash = generate_password_hash(str(password), method="scrypt")
        with self._connection() as connection:
            row = connection.execute(
                "SELECT * FROM password_reset_tokens WHERE token_hash = ?",
                (token_digest,),
            ).fetchone()
            if (
                row is None
                or row["used_at"] is not None
                or str(row["expires_at"]) <= now_iso
            ):
                raise AuthError("invalid_reset_token", 400)
            try:
                cursor = connection.execute(
                    "UPDATE password_reset_tokens SET used_at = ? "
                    "WHERE id = ? AND used_at IS NULL",
                    (now_iso, int(row["id"])),
                )
                if cursor.rowcount != 1:
                    connection.rollback()
                    raise AuthError("invalid_reset_token", 400)
                connection.execute(
                    "UPDATE users SET password_hash = ?, updated_at = ? WHERE id = ?",
                    (password_hash, now_iso, int(row["user_id"])),
                )
                connection.execute(
                    "UPDATE auth_sessions SET revoked_at = ? "
                    "WHERE user_id = ? AND revoked_at IS NULL",
                    (now_iso, int(row["user_id"])),
                )
                connection.execute(
                    "UPDATE password_reset_tokens SET used_at = ? "
                    "WHERE user_id = ? AND used_at IS NULL",
                    (now_iso, int(row["user_id"])),
                )
                connection.commit()
            except sqlite3.Error as exc:
                connection.rollback()
                raise AuthError("invalid_reset_token", 400) from exc

    # ------------------------------------------------------------------ propriété des revues
    def get_review_owner(self, job_id: str) -> int | None:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT user_id FROM review_ownership WHERE job_id = ?", (job_id,)
            ).fetchone()
            return int(row["user_id"]) if row is not None else None

    def ownership_map(self) -> dict[str, int]:
        with self._connection() as connection:
            rows = connection.execute("SELECT job_id, user_id FROM review_ownership").fetchall()
        return {str(row["job_id"]): int(row["user_id"]) for row in rows}

    def claim_review(self, job_id: str, user_id: int) -> None:
        if not isinstance(job_id, str) or not JOB_ID_RE.fullmatch(job_id):
            raise AuthError("invalid_review_id", 400)
        now = self._now_iso()
        with self._connection() as connection:
            row = connection.execute(
                "SELECT user_id FROM review_ownership WHERE job_id = ?", (job_id,)
            ).fetchone()
            if row is not None:
                if int(row["user_id"]) == int(user_id):
                    return
                raise AuthError("review_owner_exists", 409)
            try:
                connection.execute(
                    "INSERT INTO review_ownership (job_id, user_id, created_at) VALUES (?, ?, ?)",
                    (job_id, int(user_id), now),
                )
                connection.commit()
            except sqlite3.IntegrityError as exc:
                connection.rollback()
                existing = connection.execute(
                    "SELECT user_id FROM review_ownership WHERE job_id = ?", (job_id,)
                ).fetchone()
                if existing is not None and int(existing["user_id"]) == int(user_id):
                    return
                raise AuthError("review_owner_exists", 409) from exc

    def assign_review(self, admin_user: dict[str, Any], job_id: str, target: Any) -> dict[str, Any]:
        if admin_user.get("role") != "admin":
            raise AuthError("admin_required", 403)
        if not isinstance(job_id, str) or not JOB_ID_RE.fullmatch(job_id):
            raise AuthError("invalid_review_id", 400)
        with self._connection() as connection:
            if isinstance(target, int) and not isinstance(target, bool):
                target_row = self._user_row(connection, target)
            elif isinstance(target, str) and target.strip().isdigit():
                target_row = self._user_row(connection, int(target.strip()))
            elif isinstance(target, str) and target.strip():
                target_row = self._user_by_email(connection, target.strip().lower())
            else:
                target_row = None
            if target_row is None:
                raise AuthError("user_not_found", 404)
            existing = connection.execute(
                "SELECT user_id FROM review_ownership WHERE job_id = ?", (job_id,)
            ).fetchone()
            if existing is not None:
                raise AuthError("review_owner_exists", 409)
            now = self._now_iso()
            try:
                connection.execute(
                    "INSERT INTO review_ownership (job_id, user_id, created_at) VALUES (?, ?, ?)",
                    (job_id, int(target_row["id"]), now),
                )
                connection.commit()
            except sqlite3.IntegrityError as exc:
                connection.rollback()
                raise AuthError("review_owner_exists", 409) from exc
            owner = self._public_user(target_row)
        logger.info(
            "Analyse %s attribuée par admin %s à l'utilisateur %s.",
            job_id,
            admin_user.get("id"),
            owner["id"],
        )
        return {"job_id": job_id, "user": owner, "created_at": now}

    def can_access_review(self, user: dict[str, Any], job_id: str) -> bool:
        owner_id = self.get_review_owner(job_id)
        if owner_id is not None:
            return owner_id == int(user["id"])
        return user.get("role") == "admin"

    def visible_jobs(
        self,
        user: dict[str, Any],
        jobs: list[dict[str, Any]],
        *,
        include_unowned_for_admin: bool = False,
    ) -> list[dict[str, Any]]:
        ownership = self.ownership_map()
        visible: list[dict[str, Any]] = []
        for job in jobs:
            job_id = str(job.get("id") or "")
            owner_id = ownership.get(job_id)
            if owner_id is not None:
                if owner_id == int(user["id"]):
                    visible.append(job)
            elif include_unowned_for_admin and user.get("role") == "admin":
                visible.append(job)
        return visible

    def unowned_jobs(
        self, user: dict[str, Any], jobs: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        if user.get("role") != "admin":
            raise AuthError("admin_required", 403)
        return self.visible_jobs(user, jobs, include_unowned_for_admin=True)
