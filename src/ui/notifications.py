"""Notifications email CodeGuard AI : SMTP centralisé, sécurisé et localisé."""

from __future__ import annotations

import base64
import hashlib
import html
import json
import logging
import os
import re
import smtplib
import ssl
import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from email.message import EmailMessage
from email.utils import formataddr
from pathlib import Path
from typing import Any
from urllib.parse import quote

from src.ui.messages import normalize_language, tr

logger = logging.getLogger(__name__)

EMAIL_RE = re.compile(
    r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$"
)
HOST_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9.:-]{0,252}[A-Za-z0-9])?$")
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "[::1]"}
SECURITY_MODES = ("starttls", "ssl", "none")
DEFAULT_FROM_NAME = "CodeGuard AI"
SMTP_CONNECT_ATTEMPTS = 2
SMTP_RETRY_DELAY_SECONDS = 0.25
TRANSIENT_SMTP_ERRORS = (
    smtplib.SMTPServerDisconnected,
    smtplib.SMTPConnectError,
    TimeoutError,
    ConnectionError,
)


class NotificationError(RuntimeError):
    """Erreur d'envoi de notification, sans détail sensible."""


class SmtpConfigError(ValueError):
    """Erreur de configuration SMTP avec code public stable."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def is_valid_email(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    email = value.strip()
    if not email or len(email) > 254:
        return False
    if any(char in email for char in "\r\n\t"):
        return False
    if ".." in email or email.startswith(".") or email.endswith("."):
        return False
    if "@" not in email or email.count("@") != 1:
        return False
    local, domain = email.split("@", 1)
    if not local or len(local) > 64 or local.startswith(".") or local.endswith("."):
        return False
    if domain.startswith(".") or domain.endswith(".") or ".." in domain:
        return False
    return EMAIL_RE.fullmatch(email) is not None


def mask_email(email: Any) -> str | None:
    value = str(email or "").strip()
    if not value or "@" not in value:
        return None
    local, domain = value.split("@", 1)
    return f"{local[:1]}***@{domain}"


def _as_bool(value: Any, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in ("1", "true", "yes", "on"):
            return True
        if lowered in ("0", "false", "no", "off", ""):
            return False
    if isinstance(value, int):
        return bool(value)
    return default


def _as_port(value: Any, default: int = 587) -> int:
    try:
        port = int(value)
    except (TypeError, ValueError):
        return default
    return port if 1 <= port <= 65535 else default


def _as_timeout(value: Any, default: int = 15) -> int:
    try:
        timeout = int(value)
    except (TypeError, ValueError):
        return default
    return timeout if 1 <= timeout <= 120 else default


def _clean_base_url(value: Any) -> str:
    text = str(value or "").strip().rstrip("/")
    if not text:
        return "http://127.0.0.1:5000"
    if not text.startswith(("http://", "https://")):
        return "http://127.0.0.1:5000"
    if any(char in text for char in "\r\n\t "):
        return "http://127.0.0.1:5000"
    return text


def _clean_from_name(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return DEFAULT_FROM_NAME
    if any(ord(char) < 32 or char in "\r\n\t" for char in text):
        raise SmtpConfigError("smtp_config_invalid")
    if len(text) > 100:
        raise SmtpConfigError("smtp_config_invalid")
    return text


def _clean_host(value: Any) -> str:
    text = str(value or "").strip()
    if not text or len(text) > 253 or not HOST_RE.fullmatch(text):
        raise SmtpConfigError("smtp_config_invalid")
    if ".." in text or text.startswith((".", "-", ":")) or text.endswith((".", "-", ":")):
        raise SmtpConfigError("smtp_config_invalid")
    return text


def _now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


@dataclass(frozen=True)
class SmtpConfig:
    host: str = ""
    port: int = 587
    username: str = ""
    password: str = ""
    from_addr: str = ""
    from_name: str = DEFAULT_FROM_NAME
    use_tls: bool = True
    use_ssl: bool = False
    timeout_seconds: int = 15
    app_base_url: str = "http://127.0.0.1:5000"

    @classmethod
    def from_settings(cls, settings: Any) -> SmtpConfig:
        host = str(getattr(settings, "smtp_host", "") or "").strip()
        username = str(getattr(settings, "smtp_username", "") or "").strip()
        password = str(getattr(settings, "smtp_password", "") or "")
        from_addr = str(getattr(settings, "smtp_from", "") or "").strip()
        if not from_addr:
            from_addr = username if is_valid_email(username) else ""
        try:
            from_name = _clean_from_name(getattr(settings, "smtp_from_name", DEFAULT_FROM_NAME))
        except SmtpConfigError:
            from_name = DEFAULT_FROM_NAME
        return cls(
            host=host,
            port=_as_port(getattr(settings, "smtp_port", 587)),
            username=username,
            password=password,
            from_addr=from_addr,
            from_name=from_name,
            use_tls=_as_bool(getattr(settings, "smtp_use_tls", True), True),
            use_ssl=_as_bool(getattr(settings, "smtp_use_ssl", False), False),
            timeout_seconds=_as_timeout(getattr(settings, "smtp_timeout_seconds", 15)),
            app_base_url=_clean_base_url(getattr(settings, "app_base_url", "")),
        )

    @property
    def security(self) -> str:
        if self.use_ssl:
            return "ssl"
        if self.use_tls:
            return "starttls"
        return "none"

    def is_configured(self) -> bool:
        return bool(self.host and self.from_addr and is_valid_email(self.from_addr))

    def is_local_insecure(self) -> bool:
        return self.security == "none" and self.host.strip().lower() in LOCAL_HOSTS


def _fernet(settings: Any, config_path: Path):
    try:
        from cryptography.fernet import Fernet
    except Exception as exc:  # pragma: no cover - dépendance runtime déjà installée
        raise SmtpConfigError("smtp_crypto_unavailable") from exc
    raw_key = str(getattr(settings, "smtp_config_key", "") or "").strip()
    if raw_key:
        try:
            return Fernet(raw_key.encode("ascii"))
        except Exception:
            derived = base64.urlsafe_b64encode(hashlib.sha256(raw_key.encode("utf-8")).digest())
            return Fernet(derived)
    key_path = Path(str(getattr(settings, "smtp_key_path", "") or f"{config_path}.key"))
    if key_path.is_file():
        stored = key_path.read_bytes().strip()
        try:
            return Fernet(stored)
        except Exception as exc:
            raise SmtpConfigError("smtp_crypto_unavailable") from exc
    key_path.parent.mkdir(parents=True, exist_ok=True)
    generated = Fernet.generate_key()
    key_path.write_bytes(generated)
    try:
        os.chmod(key_path, 0o600)
    except OSError:
        pass
    return Fernet(generated)


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    tmp.replace(path)


class SmtpConfigStore:
    """Source SMTP unique : configuration admin chiffrée ou variables d'environnement."""

    def __init__(self, settings: Any) -> None:
        self.settings = settings
        raw_path = str(getattr(settings, "smtp_config_path", "") or "data/smtp_config.json")
        self.config_path = Path(raw_path)
        self.status_path = Path(f"{raw_path}.status.json")
        self._lock = threading.RLock()

    def _read_record(self) -> dict[str, Any] | None:
        if not self.config_path.is_file():
            return None
        try:
            data = json.loads(self.config_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            logger.warning("Configuration SMTP locale illisible : ignorée.")
            return None
        return data if isinstance(data, dict) else None

    def _clear_status(self) -> None:
        try:
            self.status_path.unlink(missing_ok=True)
        except OSError:
            logger.warning("Statut de vérification SMTP non supprimé.")

    def _read_status(self) -> dict[str, Any]:
        if not self.status_path.is_file():
            return {}
        try:
            data = json.loads(self.status_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _base_url(self) -> str:
        return _clean_base_url(getattr(self.settings, "app_base_url", ""))

    def _timeout(self) -> int:
        return _as_timeout(getattr(self.settings, "smtp_timeout_seconds", 15))

    def _env_config(self) -> SmtpConfig:
        return SmtpConfig.from_settings(self.settings)

    def _record_config(self, record: dict[str, Any]) -> SmtpConfig:
        if not _as_bool(record.get("enabled"), True):
            return SmtpConfig(app_base_url=self._base_url(), timeout_seconds=self._timeout())
        password = ""
        encrypted = record.get("password_encrypted")
        if isinstance(encrypted, str) and encrypted:
            try:
                token = encrypted.encode("ascii")
                password = _fernet(self.settings, self.config_path).decrypt(token).decode("utf-8")
            except Exception:
                logger.error("Déchiffrement du mot de passe SMTP impossible.")
                return SmtpConfig(app_base_url=self._base_url(), timeout_seconds=self._timeout())
        security = str(record.get("security") or "")
        if security not in SECURITY_MODES:
            security = "ssl" if _as_bool(record.get("use_ssl"), False) else (
                "starttls" if _as_bool(record.get("use_tls"), True) else "none"
            )
        return SmtpConfig(
            host=str(record.get("host") or "").strip(),
            port=_as_port(record.get("port"), 465 if security == "ssl" else 587),
            username=str(record.get("username") or "").strip(),
            password=password,
            from_addr=str(record.get("from_addr") or "").strip(),
            from_name=str(record.get("from_name") or DEFAULT_FROM_NAME),
            use_tls=security == "starttls",
            use_ssl=security == "ssl",
            timeout_seconds=self._timeout(),
            app_base_url=self._base_url(),
        )

    def effective_config(self) -> SmtpConfig:
        record = self._read_record()
        if record is not None:
            return self._record_config(record)
        return self._env_config()

    def is_configured(self) -> bool:
        return self.effective_config().is_configured()

    def public(self) -> dict[str, Any]:
        record = self._read_record()
        if record is not None:
            config = self._record_config(record)
            enabled = _as_bool(record.get("enabled"), True)
            source = "admin"
            updated_at = record.get("updated_at")
        else:
            config = self._env_config()
            enabled = config.is_configured()
            source = "environment" if enabled else "none"
            updated_at = None
        status = self._read_status()
        security = config.security if config.is_configured() else (
            str(record.get("security")) if record and record.get("security") in SECURITY_MODES else "starttls"  # noqa: E501
        )
        return {
            "enabled": bool(enabled),
            "configured": bool(enabled and config.is_configured()),
            "available": bool(enabled and config.is_configured()),
            "source": source,
            "host": config.host,
            "port": config.port,
            "from_addr": config.from_addr,
            "from_name": config.from_name,
            "username": config.username,
            "password_configured": bool(config.password),
            "security": security,
            "insecure_local": bool(config.is_configured() and config.is_local_insecure()),
            "warning": "insecure_local" if config.is_configured() and config.is_local_insecure() else None,  # noqa: E501
            "last_check_at": status.get("last_check_at"),
            "last_check_ok": status.get("last_check_ok"),
            "last_check_error": status.get("last_check_error"),
            "updated_at": updated_at,
        }

    def save(self, data: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(data, dict):
            raise SmtpConfigError("smtp_config_invalid")
        with self._lock:
            existing = self._read_record()
            existing_config = self._record_config(existing) if existing else self._env_config()
            enabled = _as_bool(data.get("enabled", True), True)
            raw_host = data.get("host", existing_config.host if existing else "")
            raw_from = data.get("from_addr", data.get("smtp_from", existing_config.from_addr if existing else ""))  # noqa: E501
            raw_from_name = data.get("from_name", existing_config.from_name if existing else DEFAULT_FROM_NAME)  # noqa: E501
            raw_username = data.get("username", data.get("smtp_username", existing_config.username if existing else ""))  # noqa: E501
            raw_port = data.get("port", data.get("smtp_port", existing_config.port if existing else 587))  # noqa: E501
            try:
                from_name = _clean_from_name(raw_from_name)
            except SmtpConfigError:
                raise
            if not isinstance(raw_username, str):
                raise SmtpConfigError("smtp_config_invalid")
            username = raw_username.strip()
            if len(username) > 255 or any(char in username for char in "\r\n\t"):
                raise SmtpConfigError("smtp_config_invalid")
            raw_password = data.get("password")
            if raw_password is not None and not isinstance(raw_password, str):
                raise SmtpConfigError("smtp_config_invalid")
            password = raw_password if isinstance(raw_password, str) else ""
            if len(password) > 512:
                raise SmtpConfigError("smtp_config_invalid")

            security = self._resolve_security(data, existing_config)
            host = ""
            from_addr = ""
            port = 465 if security == "ssl" else 587
            if enabled or raw_host or raw_from:
                host = _clean_host(raw_host)
            if enabled or raw_from:
                if not isinstance(raw_from, str) or not is_valid_email(raw_from):
                    raise SmtpConfigError("smtp_config_invalid")
                from_addr = raw_from.strip()
            if raw_port not in (None, ""):
                if isinstance(raw_port, bool):
                    raise SmtpConfigError("smtp_config_invalid")
                try:
                    port = int(raw_port)
                except (TypeError, ValueError) as exc:
                    raise SmtpConfigError("smtp_config_invalid") from exc
                if not 1 <= port <= 65535:
                    raise SmtpConfigError("smtp_config_invalid")
            elif enabled:
                port = 465 if security == "ssl" else 587
            if enabled:
                if not host or not from_addr:
                    raise SmtpConfigError("smtp_config_invalid")
                if security == "none" and host.lower() not in LOCAL_HOSTS:
                    raise SmtpConfigError("smtp_insecure_not_allowed")

            encrypted = ""
            if password:
                encrypted = _fernet(self.settings, self.config_path).encrypt(
                    password.encode("utf-8")
                ).decode("ascii")
            elif existing and enabled and isinstance(existing.get("password_encrypted"), str):
                encrypted = str(existing["password_encrypted"])
            record = {
                "enabled": enabled,
                "host": host,
                "port": port,
                "from_addr": from_addr,
                "from_name": from_name,
                "username": username,
                "security": security,
                "use_tls": security == "starttls",
                "use_ssl": security == "ssl",
                "password_encrypted": encrypted,
                "updated_at": _now_iso(),
            }
            _atomic_write_json(self.config_path, record)
            self._clear_status()
            return self.public()

    @staticmethod
    def _resolve_security(data: dict[str, Any], existing: SmtpConfig) -> str:
        raw = data.get("security")
        if raw not in (None, ""):
            value = str(raw).strip().lower()
            aliases = {"tls": "starttls", "starttls": "starttls", "ssl": "ssl", "none": "none"}
            if value not in aliases:
                raise SmtpConfigError("smtp_config_invalid")
            return aliases[value]
        if "use_ssl" in data or "use_tls" in data:
            use_ssl = _as_bool(data.get("use_ssl"), existing.use_ssl)
            use_tls = _as_bool(data.get("use_tls"), existing.use_tls)
            if use_ssl and use_tls:
                raise SmtpConfigError("smtp_config_invalid")
            if use_ssl:
                return "ssl"
            if use_tls:
                return "starttls"
            return "none"
        return existing.security

    def disable(self) -> dict[str, Any]:
        with self._lock:
            existing = self._read_record()
            base = self._record_config(existing) if existing else self._env_config()
            record = {
                "enabled": False,
                "host": base.host,
                "port": base.port,
                "from_addr": base.from_addr,
                "from_name": base.from_name,
                "username": base.username,
                "security": base.security,
                "use_tls": base.use_tls,
                "use_ssl": base.use_ssl,
                "password_encrypted": (
                    existing.get("password_encrypted", "") if existing else ""
                ),
                "updated_at": _now_iso(),
            }
            _atomic_write_json(self.config_path, record)
            self._clear_status()
            return self.public()

    def update_check(self, ok: bool, error_code: str | None = None) -> dict[str, Any]:
        with self._lock:
            status = {
                "last_check_at": _now_iso(),
                "last_check_ok": bool(ok),
                "last_check_error": None if ok else (error_code or "smtp_connection_failed"),
            }
            _atomic_write_json(self.status_path, status)
            return self.public()


def _format_date(value: Any, lang: str) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        pattern = "%d/%m/%Y %H:%M UTC" if lang == "fr" else "%Y-%m-%d %H:%M UTC"
        return parsed.strftime(pattern)
    except ValueError:
        return text[:40]


def build_email_content(
    presentation: dict[str, Any],
    language: str,
    app_base_url: str,
    *,
    recipient_name: str | None = None,
) -> dict[str, str]:
    """Construit un email localisé (texte + HTML) sans donnée inventée ni secret."""
    lang = normalize_language(language)
    status = str(presentation.get("status") or "incomplete")
    partial = bool(presentation.get("partial"))
    if status == "error":
        subject = tr(lang, "email.subject.error")
        intro = tr(lang, "email.intro.error")
    elif status == "incomplete" or partial:
        subject = tr(lang, "email.subject.partial")
        intro = tr(lang, "email.intro.partial")
    else:
        subject = tr(lang, "email.subject.done")
        intro = tr(lang, "email.intro.done")
    summary = presentation.get("summary") if isinstance(presentation.get("summary"), dict) else {}
    critical = int(summary.get("critical") or 0)
    important = int(summary.get("important") or 0)
    remarks = int(summary.get("remarks") or 0)
    project_name = presentation.get("project_name") or (
        (presentation.get("project") or {}).get("name")
        if isinstance(presentation.get("project"), dict)
        else ""
    )
    base = _clean_base_url(app_base_url)
    review_id = str(presentation.get("id") or "")
    report_url = f"{base}/reports?review={quote(review_id, safe='')}&lang={lang}" if review_id else base  # noqa: E501
    app_url = f"{base}/?lang={lang}"
    status_label = presentation.get("status_label") or status
    summary_text = presentation.get("summary_text") or ""
    result_text = f"{status_label} — {summary_text}" if summary_text else str(status_label)
    finished_at = _format_date(presentation.get("finished_at") or presentation.get("date"), lang)
    safe_name = str(recipient_name or "").strip()
    greeting = (
        tr(lang, "email.greeting_named", name=safe_name)
        if safe_name
        else tr(lang, "email.greeting")
    )
    counts_text = tr(
        lang, "email.counts", critical=critical, important=important, remarks=remarks
    )
    critical_text = tr(lang, "email.has_critical" if critical > 0 else "email.no_critical")
    error = presentation.get("error")
    error_text = (
        tr(lang, "email.error_detail", error=str(error["message"]))
        if isinstance(error, dict) and error.get("message")
        else ""
    )
    project_line = tr(lang, "email.project", project=project_name or "—")
    review_line = tr(lang, "email.review_id", review_id=review_id or "—")
    finished_line = tr(lang, "email.finished_at", date=finished_at or "—")
    result_line = tr(lang, "email.result", result=result_text)
    report_line = tr(lang, "email.report_link", url=report_url)
    app_line = tr(lang, "email.app_link", url=app_url)
    footer = tr(lang, "email.footer")
    lines = [
        greeting,
        "",
        intro,
        "",
        project_line,
        review_line,
        finished_line,
        result_line,
        counts_text,
        critical_text,
    ]
    if error_text:
        lines.append(error_text)
    lines.extend(["", report_line, app_line, "", footer])
    body = "\n".join(lines)

    esc = html.escape
    dir_attr = "rtl" if lang == "ar" else "ltr"
    align = "right" if lang == "ar" else "left"
    button_label = tr(lang, "email.button")
    rows = [
        (tr(lang, "email.label.project"), project_name or "—"),
        (tr(lang, "email.label.review_id"), review_id or "—"),
        (tr(lang, "email.label.finished_at"), finished_at or "—"),
        (tr(lang, "email.label.status"), str(status_label)),
        (tr(lang, "email.label.summary"), counts_text),
    ]
    rows_html = "".join(
        "<tr>"
        f"<td style=\"padding:8px 12px;color:#64748b;font-size:13px;vertical-align:top;text-align:{align};\">{esc(label)}</td>"  # noqa: E501
        f"<td style=\"padding:8px 12px;color:#0f172a;font-size:13px;font-weight:600;text-align:{align};\">{esc(str(value))}</td>"  # noqa: E501
        "</tr>"
        for label, value in rows
    )
    error_html = (
        f"<p style=\"margin:16px 0 0;padding:12px 14px;border-radius:10px;background:#fff1f2;"
        f"color:#9f1239;font-size:13px;line-height:1.5;\">{esc(error_text)}</p>"
        if error_text
        else ""
    )
    html_body = (
        f"<!doctype html><html lang=\"{lang}\" dir=\"{dir_attr}\"><body style=\"margin:0;padding:24px;"  # noqa: E501
        "background:#f1f5f9;font-family:Arial,Helvetica,sans-serif;color:#0f172a;\">"
        "<table role=\"presentation\" width=\"100%\" cellpadding=\"0\" cellspacing=\"0\" "
        "style=\"max-width:620px;margin:0 auto;background:#ffffff;border-radius:16px;overflow:hidden;"  # noqa: E501
        "border:1px solid #e2e8f0;\">"
        "<tr><td style=\"padding:24px 28px;background:#0f172a;color:#ffffff;\">"
        "<table role=\"presentation\" cellpadding=\"0\" cellspacing=\"0\"><tr>"
        "<td style=\"width:44px;height:44px;border-radius:12px;background:#2563eb;color:#ffffff;"
        "font-size:18px;font-weight:800;text-align:center;vertical-align:middle;\">CG</td>"
        "<td style=\"padding-" + ("right" if lang == "ar" else "left") + ":12px;\">"
        "<div style=\"font-size:20px;font-weight:800;letter-spacing:-0.2px;\">CodeGuard AI</div>"
        f"<div style=\"font-size:12px;color:#cbd5e1;margin-top:2px;\">{esc(tr(lang, 'email.brand_tagline'))}</div>"  # noqa: E501
        "</td></tr></table></td></tr>"
        f"<tr><td style=\"padding:28px;text-align:{align};\">"
        f"<p style=\"margin:0 0 8px;font-size:15px;color:#334155;\">{esc(greeting)}</p>"
        f"<h1 style=\"margin:0 0 18px;font-size:20px;line-height:1.35;color:#0f172a;\">{esc(intro)}</h1>"  # noqa: E501
        "<table role=\"presentation\" width=\"100%\" cellpadding=\"0\" cellspacing=\"0\" "
        f"style=\"border:1px solid #e2e8f0;border-radius:12px;border-collapse:separate;overflow:hidden;text-align:{align};\">"  # noqa: E501
        f"{rows_html}</table>"
        f"<p style=\"margin:16px 0 0;font-size:13px;line-height:1.55;color:#334155;\">{esc(result_text)}</p>"  # noqa: E501
        f"<p style=\"margin:12px 0 0;font-size:13px;line-height:1.55;color:#334155;\">{esc(critical_text)}</p>"  # noqa: E501
        f"{error_html}"
        f"<div style=\"margin:24px 0 0;text-align:{align};\">"
        f"<a href=\"{esc(report_url, quote=True)}\" style=\"display:inline-block;padding:12px 20px;"
        "border-radius:10px;background:#2563eb;color:#ffffff;text-decoration:none;font-size:14px;"
        f"font-weight:700;\">{esc(button_label)}</a></div>"
        f"<p style=\"margin:18px 0 0;font-size:12px;line-height:1.5;color:#64748b;word-break:break-all;\">"  # noqa: E501
        f"{esc(app_line)}</p>"
        "</td></tr>"
        f"<tr><td style=\"padding:16px 28px;background:#f8fafc;border-top:1px solid #e2e8f0;"
        f"font-size:11px;line-height:1.5;color:#64748b;text-align:{align};\">{esc(footer)}</td></tr>"  # noqa: E501
        "</table></body></html>"
    )
    return {
        "subject": subject,
        "body": body,
        "html": html_body,
        "report_url": report_url,
    }


def build_test_email_content(
    language: str, app_base_url: str, *, recipient_name: str | None = None
) -> dict[str, str]:
    lang = normalize_language(language)
    base = _clean_base_url(app_base_url)
    safe_name = str(recipient_name or "").strip()
    greeting = (
        tr(lang, "email.greeting_named", name=safe_name)
        if safe_name
        else tr(lang, "email.greeting")
    )
    app_url = f"{base}/?lang={lang}"
    lines = [greeting, "", tr(lang, "email.test.body"), "", tr(lang, "email.app_link", url=app_url), "", tr(lang, "email.footer")]  # noqa: E501
    body = "\n".join(lines)
    esc = html.escape
    html_body = (
        f"<!doctype html><html lang=\"{lang}\" dir=\"{'rtl' if lang == 'ar' else 'ltr'}\"><body "
        "style=\"margin:0;padding:24px;background:#f1f5f9;font-family:Arial,Helvetica,sans-serif;\">"  # noqa: E501
        "<div style=\"max-width:560px;margin:0 auto;background:#ffffff;border:1px solid #e2e8f0;"
        "border-radius:16px;padding:24px;\">"
        "<div style=\"font-size:20px;font-weight:800;color:#0f172a;\">CodeGuard AI</div>"
        f"<p style=\"margin:18px 0 8px;font-size:14px;color:#334155;\">{esc(greeting)}</p>"
        f"<p style=\"margin:0;font-size:14px;line-height:1.55;color:#0f172a;\">{esc(tr(lang, 'email.test.body'))}</p>"  # noqa: E501
        f"<p style=\"margin:16px 0 0;font-size:12px;color:#64748b;word-break:break-all;\">"
        f"{esc(tr(lang, 'email.app_link', url=app_url))}</p></div></body></html>"
    )
    return {
        "subject": tr(lang, "email.test.subject"),
        "body": body,
        "html": html_body,
        "app_url": app_url,
    }


class EmailNotifier:
    """Envoi SMTP réel ; toutes les erreurs sont converties en NotificationError sans secret."""

    def __init__(self, config: SmtpConfig | Any) -> None:
        self._source = config
        self._fixed = config if isinstance(config, SmtpConfig) else None

    @property
    def config(self) -> SmtpConfig:
        if self._fixed is not None:
            return self._fixed
        source = self._source
        resolver = getattr(source, "effective_config", None)
        if callable(resolver):
            return resolver()
        return SmtpConfig.from_settings(source)

    def is_configured(self) -> bool:
        return self.config.is_configured()

    def _open_connection(self, config: SmtpConfig) -> smtplib.SMTP:
        """Ouvre une session ; seuls les échecs de connexion transitoires sont retentés."""
        last_exc: Exception | None = None
        for attempt in range(1, SMTP_CONNECT_ATTEMPTS + 1):
            server: smtplib.SMTP | None = None
            try:
                if config.use_ssl:
                    server = smtplib.SMTP_SSL(
                        config.host,
                        config.port,
                        timeout=config.timeout_seconds,
                        context=ssl.create_default_context(),
                    )
                else:
                    server = smtplib.SMTP(
                        config.host, config.port, timeout=config.timeout_seconds
                    )
                server.ehlo()
                if config.use_tls and not config.use_ssl:
                    server.starttls(context=ssl.create_default_context())
                    server.ehlo()
                if config.username and config.password:
                    server.login(config.username, config.password)
                elif config.username:
                    server.login(config.username, "")
                return server
            except Exception as exc:  # noqa: BLE001 - converti sans détail sensible
                last_exc = exc
                if server is not None:
                    try:
                        server.close()
                    except Exception:  # noqa: BLE001 - fermeture best effort
                        pass
                transient = isinstance(exc, TRANSIENT_SMTP_ERRORS)
                if not transient or attempt >= SMTP_CONNECT_ATTEMPTS:
                    raise
                time.sleep(SMTP_RETRY_DELAY_SECONDS)
        raise last_exc if last_exc is not None else RuntimeError("SMTP indisponible")

    def _deliver(
        self, *, to: str, subject: str, body: str, html_body: str | None = None
    ) -> None:
        if not is_valid_email(to):
            raise NotificationError("Adresse email destinataire invalide.")
        config = self.config
        if not config.is_configured():
            raise NotificationError("Configuration SMTP incomplète.")
        message = EmailMessage()
        message["Subject"] = subject
        message["From"] = formataddr((config.from_name, config.from_addr))
        message["To"] = to.strip()
        message.set_content(body, charset="utf-8")
        if html_body:
            message.add_alternative(html_body, subtype="html", charset="utf-8")
        try:
            server = self._open_connection(config)
            with server:
                server.send_message(message)
        except NotificationError:
            raise
        except Exception as exc:  # noqa: BLE001 - aucun détail SMTP sensible exposé
            raise NotificationError(f"Échec de l'envoi SMTP ({type(exc).__name__}).") from exc

    def test_connection(self) -> None:
        config = self.config
        if not config.is_configured():
            raise NotificationError("Configuration SMTP incomplète.")
        try:
            server = self._open_connection(config)
            with server:
                noop = getattr(server, "noop", None)
                if callable(noop):
                    noop()
        except NotificationError:
            raise
        except Exception as exc:  # noqa: BLE001 - aucun détail SMTP sensible exposé
            raise NotificationError(
                f"Échec de la connexion SMTP ({type(exc).__name__})."
            ) from exc

    def send(
        self,
        *,
        to: str,
        language: str,
        presentation: dict[str, Any],
        recipient_name: str | None = None,
    ) -> None:
        config = self.config
        content = build_email_content(
            presentation, language, config.app_base_url, recipient_name=recipient_name
        )
        self._deliver(
            to=to,
            subject=content["subject"],
            body=content["body"],
            html_body=content.get("html"),
        )

    def send_test(
        self,
        *,
        to: str,
        language: str,
        recipient_name: str | None = None,
    ) -> None:
        config = self.config
        content = build_test_email_content(
            language, config.app_base_url, recipient_name=recipient_name
        )
        self._deliver(
            to=to,
            subject=content["subject"],
            body=content["body"],
            html_body=content.get("html"),
        )

    def send_password_reset(
        self,
        *,
        to: str,
        language: str,
        token: str,
        expires_minutes: int = 30,
    ) -> None:
        content = build_password_reset_content(
            language, token, self.config.app_base_url, expires_minutes
        )
        self._deliver(to=to, subject=content["subject"], body=content["body"])


def build_password_reset_content(
    language: str,
    token: str,
    app_base_url: str,
    expires_minutes: int = 30,
) -> dict[str, str]:
    lang = normalize_language(language)
    base = _clean_base_url(app_base_url)
    reset_url = f"{base}/reset-password?token={quote(str(token), safe='')}&lang={lang}"
    lines = [
        tr(lang, "email.reset.intro"),
        "",
        tr(lang, "email.reset.link", url=reset_url),
        tr(lang, "email.reset.expiry", minutes=max(1, int(expires_minutes))),
        tr(lang, "email.reset.ignore"),
        "",
        tr(lang, "email.footer"),
    ]
    return {
        "subject": tr(lang, "email.reset.subject"),
        "body": "\n".join(lines),
        "reset_url": reset_url,
    }


def smtp_is_configured(settings: Any) -> bool:
    return SmtpConfig.from_settings(settings).is_configured()
