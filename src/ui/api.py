"""API REST CodeGuard AI : adaptateurs, validation stricte et téléchargements sécurisés."""

from __future__ import annotations

import hmac
import io
import json
import logging
import re
import zipfile
from typing import Any

from flask import request, send_file

from src.core.redaction import mask_finding_payload
from src.services.github_service import GitHubService, GitHubServiceError
from src.ui.auth import PASSWORD_REQUIREMENTS, AuthError, AuthService
from src.ui.benchmarks import (
    TASK_TITLES,
    BenchmarkAccessError,
    build_instance_view,
    build_synthesis_view,
    build_task_view,
)
from src.ui.evaluation_access import (
    is_report_allowed,
    ownership_from_jobs,
    sanitize_public_payload,
    visible_report_ids,
)
from src.ui.evaluation_presentation import compare_views
from src.ui.jobs import REPORT_NAMES, JobConflictError, JobRegistry, user_scoped_slug
from src.ui.messages import DEFAULT_LANGUAGE, SUPPORTED_LANGUAGES, normalize_language, tr
from src.ui.notifications import (
    EmailNotifier,
    SmtpConfigError,
    SmtpConfigStore,
    is_valid_email,
)
from src.ui.pdf import (
    PDF_AVAILABLE,
    PDF_SECTION_TYPES,
    PdfSectionError,
    PdfUnavailableError,
    generate_pdf,
)
from src.ui.presentation import (
    REPORT_ORDER,
    build_dashboard,
    build_history,
    build_notification_history,
    build_review_presentation,
    build_status,
)

logger = logging.getLogger(__name__)

JOB_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,200}$")
WORKSPACE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,180}$")
MAX_LLM_CALLS_LIMIT = 10000


class ApiError(Exception):
    def __init__(
        self,
        code: str,
        status: int = 400,
        *,
        details: dict[str, Any] | None = None,
        language: str | None = None,
    ) -> None:
        super().__init__(code)
        self.code = code
        self.status = status
        self.details = details
        self.language = language


def _header_language() -> str:
    header = request.headers.get("Accept-Language", "")
    for part in header.split(","):
        candidate = part.split(";")[0].strip().lower().replace("_", "-").split("-")[0]
        if candidate in SUPPORTED_LANGUAGES:
            return candidate
    return DEFAULT_LANGUAGE


def _resolve_language(data: dict[str, Any] | None = None) -> str:
    raw: Any = None
    provided = False
    if isinstance(data, dict):
        for key in ("language", "lang"):
            if key in data and data[key] not in (None, ""):
                raw = data[key]
                provided = True
                break
    if not provided:
        for key in ("lang", "language"):
            value = request.args.get(key)
            if value not in (None, ""):
                raw = value
                provided = True
                break
    if provided:
        if not isinstance(raw, str) or raw.strip().lower() not in SUPPORTED_LANGUAGES:
            raise ApiError("invalid_language", 400, language=DEFAULT_LANGUAGE)
        return raw.strip().lower()
    return _header_language()


def _best_language() -> str:
    try:
        return _resolve_language()
    except ApiError:
        return DEFAULT_LANGUAGE


def error_response(
    code: str,
    status: int = 400,
    *,
    details: dict[str, Any] | None = None,
    language: str | None = None,
):
    from flask import jsonify

    lang = normalize_language(language or _best_language())
    payload: dict[str, Any] = {
        "error": {
            "code": code,
            "message": tr(lang, f"error.{code}"),
        }
    }
    if details:
        payload["error"]["details"] = details
    response = jsonify(payload)
    response.status_code = status
    response.headers["Cache-Control"] = "no-store"
    return response


def _check_job_id(job_id: str, language: str | None = None) -> None:
    if not isinstance(job_id, str) or ".." in job_id or not JOB_ID_RE.fullmatch(job_id):
        raise ApiError("invalid_review_id", 400, language=language)


def _parse_bool(value: Any, *, field: str, language: str | None = None) -> bool:
    if value is None:
        return False
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in ("1", "true", "yes", "on"):
            return True
        if lowered in ("0", "false", "no", "off", ""):
            return False
    raise ApiError("invalid_request", 400, details={"field": field}, language=language)


def _parse_submission(data: dict[str, Any], language: str) -> dict[str, Any]:
    raw_url = data.get("pr_url")
    if raw_url is None or (isinstance(raw_url, str) and not raw_url.strip()):
        raise ApiError("missing_pr_url", 400, language=language)
    if not isinstance(raw_url, str):
        raise ApiError("invalid_pr_url", 400, language=language)
    pr_url = raw_url.strip()
    try:
        owner, repository, number = GitHubService.parse_pr_url(pr_url)
        slug_raw = f"{owner}_{repository}_{number}".lower()
        if ".." in slug_raw or not SLUG_RE.fullmatch(slug_raw):
            raise ValueError("slug invalide")
    except ValueError as exc:
        raise ApiError("invalid_pr_url", 400, language=language) from exc

    raw_workspace = data.get("workspace_name")
    workspace: str | None = None
    if raw_workspace is not None and raw_workspace != "":
        if not isinstance(raw_workspace, str):
            raise ApiError("invalid_workspace", 400, language=language)
        workspace = raw_workspace.strip() or None
        if workspace is not None and (".." in workspace or not WORKSPACE_RE.fullmatch(workspace)):
            raise ApiError("invalid_workspace", 400, language=language)

    raw_budget = data.get("max_llm_calls")
    budget: int | None = None
    if raw_budget is not None and raw_budget != "":
        if isinstance(raw_budget, bool):
            raise ApiError("invalid_max_llm_calls", 400, language=language)
        if isinstance(raw_budget, int):
            budget = raw_budget
        elif isinstance(raw_budget, str) and re.fullmatch(r"\d+", raw_budget.strip()):
            budget = int(raw_budget.strip())
        else:
            raise ApiError("invalid_max_llm_calls", 400, language=language)
        if budget < 1 or budget > MAX_LLM_CALLS_LIMIT:
            raise ApiError("invalid_max_llm_calls", 400, language=language)

    no_llm = _parse_bool(data.get("no_llm"), field="no_llm", language=language)
    run_datasets = _parse_bool(data.get("run_datasets"), field="run_datasets", language=language)

    raw_email = data.get("notify_email")
    notify_email: str | None = None
    if raw_email is not None and raw_email != "":
        if not isinstance(raw_email, str) or not is_valid_email(raw_email):
            raise ApiError("invalid_email", 400, language=language)
        notify_email = raw_email.strip()

    return {
        "pr_url": pr_url,
        "slug": slug_raw,
        "workspace_name": workspace,
        "no_llm": no_llm,
        "run_datasets": run_datasets,
        "max_llm_calls": budget,
        "notify_email": notify_email,
        "language": language,
    }


def _submission_payload() -> dict[str, Any]:
    raw_json = request.get_json(silent=True)
    if isinstance(raw_json, dict):
        return raw_json
    if request.form:
        return request.form.to_dict(flat=True)
    raise ApiError("invalid_request", 400, language=DEFAULT_LANGUAGE)


def _json_file_bytes(path) -> bytes:
    data = json.loads(path.read_text(encoding="utf-8"))
    sanitized = mask_finding_payload(data)
    return json.dumps(sanitized, ensure_ascii=False, indent=2, default=str).encode("utf-8")


def _filename_part(value: Any, fallback: str = "report") -> str:
    text = re.sub(r"[^A-Za-z0-9._-]+", "_", str(value or "")).strip("._-")
    return text[:80] or fallback


def _first_field(data: dict[str, Any], *names: str) -> Any:
    for name in names:
        if name in data:
            return data[name]
    return None


def register_api(
    app,
    *,
    registry: JobRegistry,
    settings: Any,
    runner,
    dataset_runner,
    auth_service: AuthService,
) -> None:
    """Enregistre les routes REST et les gestionnaires d'erreurs JSON de l'API."""
    from flask import jsonify

    eval_root = app.extensions.get("benchmark_eval_dir")
    smtp_store = app.extensions.get("smtp_config_store") or SmtpConfigStore(settings)
    app.extensions["smtp_config_store"] = smtp_store

    @app.after_request
    def _api_cache_headers(response):
        if request.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    @app.errorhandler(ApiError)
    def _handle_api_error(error: ApiError):
        language = error.language or _best_language()
        return error_response(error.code, error.status, details=error.details, language=language)

    @app.errorhandler(AuthError)
    def _handle_auth_error(error: AuthError):
        return error_response(error.code, error.status, details=error.details)

    def _request_token() -> str | None:
        return request.cookies.get(auth_service.cookie_name)

    def _current_auth() -> dict[str, Any] | None:
        return auth_service.authenticate(_request_token())

    def _csrf_valid(session: dict[str, Any]) -> bool:
        supplied = request.headers.get("X-CSRF-Token", "")
        expected = str(session.get("csrf_token") or "")
        return bool(supplied and expected) and hmac.compare_digest(supplied, expected)

    def _require_auth(
        *, csrf: bool = False
    ) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
        state = _current_auth()
        if state is None:
            raise ApiError("auth_required", 401)
        if csrf and request.method not in ("GET", "HEAD", "OPTIONS"):
            if not _csrf_valid(state["session"]):
                raise ApiError("csrf_failed", 403)
        return state["user"], state["preferences"], state["session"]

    def _require_admin(*, csrf: bool = False) -> tuple[dict[str, Any], str]:
        user, _, _ = _require_auth(csrf=csrf)
        if user.get("role") != "admin":
            raise ApiError("admin_required", 403)
        lang = _resolve_language(request.get_json(silent=True) if request.is_json else None)
        return user, lang

    def _benchmark_scope(
        user: dict[str, Any],
    ) -> tuple[set[str], dict[str, int], list[dict[str, Any]]]:
        jobs = registry.list_jobs()
        ownership = auth_service.ownership_map()
        report_owners = ownership_from_jobs(jobs, ownership)
        allowed = visible_report_ids(eval_root, user, jobs=jobs, ownership=ownership)
        visible_jobs = auth_service.visible_jobs(user, jobs)
        return allowed, report_owners, visible_jobs

    def _verified_recipient(user: dict[str, Any], notify_email: str | None, lang: str) -> None:
        if notify_email and notify_email.casefold() != str(user.get("email") or "").casefold():
            raise ApiError("notification_email_not_verified", 400, language=lang)

    def _smtp_test_notifier():
        notifier = app.extensions.get("notifier")
        return notifier if notifier is not None else EmailNotifier(smtp_store)

    def _set_session_cookie(response, session: dict[str, Any]):
        response.set_cookie(
            auth_service.cookie_name,
            str(session["raw_token"]),
            max_age=auth_service.session_ttl,
            httponly=True,
            secure=auth_service.cookie_secure_for_request(request),
            samesite=auth_service.cookie_same_site,
            path="/",
        )
        return response

    def _clear_session_cookie(response):
        response.delete_cookie(
            auth_service.cookie_name,
            path="/",
            secure=auth_service.cookie_secure_for_request(request),
            httponly=True,
            samesite=auth_service.cookie_same_site,
        )
        return response

    def _auth_payload(
        user: dict[str, Any],
        preferences: dict[str, Any],
        session: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "authenticated": True,
            "user": user,
            "preferences": preferences,
        }
        if session is not None:
            payload["csrf_token"] = session.get("csrf_token")
            payload["session_expires_at"] = session.get("expires_at")
        return payload

    def _authorized_job(
        job_id: str, user: dict[str, Any], language: str | None = None
    ) -> dict[str, Any]:
        _check_job_id(job_id, language=language)
        job = registry.get(job_id)
        if job is None or not auth_service.can_access_review(user, job_id):
            raise ApiError("review_not_found", 404, language=language)
        return job

    @app.get("/api/config")
    def api_config():
        lang = _resolve_language()
        return jsonify(
            {
                "app_name": tr(lang, "app.name"),
                "language": lang,
                "supported_languages": list(SUPPORTED_LANGUAGES),
                "default_language": DEFAULT_LANGUAGE,
                "max_llm_calls_default": getattr(settings, "llm_max_calls_per_analysis", 20),
                "max_llm_calls_limit": MAX_LLM_CALLS_LIMIT,
                "dataset_pipeline_enabled": bool(
                    getattr(settings, "dataset_pipeline_enabled", False)
                ),
                "features": {
                    "pdf": bool(PDF_AVAILABLE),
                    "notifications": smtp_store.is_configured(),
                    "benchmarks": True,
                    "auth": True,
                    "password_reset_delivery": auth_service.has_reset_delivery,
                },
                "password_requirements": PASSWORD_REQUIREMENTS,
                "notes": {
                    "notifications_default_disabled": True,
                    "datasets_independent": tr(lang, "note.dataset_independent"),
                },
            }
        )

    @app.post("/api/auth/register")
    def api_auth_register():
        data = _submission_payload()
        lang = _resolve_language(data)
        user, preferences = auth_service.register(
            name=data.get("name"),
            email=data.get("email"),
            password=data.get("password"),
            password_confirmation=_first_field(
                data, "password_confirmation", "confirm_password", "password_confirm"
            ),
            language=lang,
        )
        session = auth_service.create_session(user["id"])
        response = jsonify(_auth_payload(user, preferences, session))
        _set_session_cookie(response, session)
        response.status_code = 201
        return response

    @app.post("/api/auth/login")
    def api_auth_login():
        data = _submission_payload()
        _resolve_language(data)
        previous = _request_token()
        if previous:
            auth_service.logout(previous)
        user, preferences, session = auth_service.login(
            email=data.get("email"),
            password=data.get("password"),
            client_ip=request.remote_addr or "unknown",
        )
        response = jsonify(_auth_payload(user, preferences, session))
        _set_session_cookie(response, session)
        response.status_code = 200
        return response

    @app.post("/api/auth/logout")
    def api_auth_logout():
        token = _request_token()
        state = auth_service.authenticate(token)
        if state is not None:
            if not _csrf_valid(state["session"]):
                raise ApiError("csrf_failed", 403)
            auth_service.logout(token)
        response = jsonify(
            {"logged_out": True, "message": tr(_best_language(), "auth.logout.success")}
        )
        _clear_session_cookie(response)
        return response

    @app.get("/api/auth/me")
    def api_auth_me():
        user, preferences, session = _require_auth()
        return jsonify(_auth_payload(user, preferences, session))

    @app.post("/api/auth/forgot-password")
    def api_auth_forgot_password():
        data = _submission_payload()
        lang = _resolve_language(data)
        result = auth_service.request_password_reset(data.get("email"), lang)
        key = (
            "auth.reset.email_generic"
            if result["delivery_configured"]
            else "auth.reset.email_unavailable"
        )
        return jsonify(
            {
                "delivery_configured": bool(result["delivery_configured"]),
                "message": tr(lang, key),
            }
        )

    @app.post("/api/auth/reset-password")
    def api_auth_reset_password():
        data = _submission_payload()
        lang = _resolve_language(data)
        password = data.get("password", data.get("new_password"))
        confirmation = _first_field(
            data, "password_confirmation", "confirm_password", "password_confirm"
        )
        auth_service.reset_password(data.get("token"), password, confirmation)
        return jsonify({"message": tr(lang, "auth.reset.success")})

    @app.put("/api/auth/profile")
    def api_auth_profile():
        user, _, session = _require_auth(csrf=True)
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise ApiError("invalid_profile", 400)
        updated_user, preferences = auth_service.update_profile(
            user["id"], data, current_session_id=session["id"]
        )
        return jsonify(_auth_payload(updated_user, preferences, session))

    @app.put("/api/auth/preferences")
    def api_auth_preferences():
        user, _, session = _require_auth(csrf=True)
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise ApiError("invalid_preferences", 400)
        preferences = auth_service.update_preferences(user["id"], data)
        return jsonify(_auth_payload(user, preferences, session))

    @app.get("/api/admin/reviews/unowned")
    def api_admin_unowned_reviews():
        user, _, _ = _require_auth()
        if user.get("role") != "admin":
            raise ApiError("admin_required", 403)
        lang = _resolve_language()
        query = request.args.get("q", request.args.get("search", ""))
        if not isinstance(query, str):
            query = ""
        query = query.strip()[:200]
        ownership = auth_service.ownership_map()
        unowned = [job for job in registry.list_jobs() if str(job.get("id") or "") not in ownership]
        filters, page, page_size = _history_options()
        return jsonify(
            build_history(
                registry,
                lang,
                query or None,
                jobs=unowned,
                filters=filters,
                page=page,
                page_size=page_size,
            )
        )

    @app.post("/api/admin/reviews/<job_id>/assign")
    def api_admin_assign_review(job_id: str):
        user, _, _ = _require_auth(csrf=True)
        if user.get("role") != "admin":
            raise ApiError("admin_required", 403)
        _check_job_id(job_id)
        job = registry.get(job_id)
        if job is None:
            raise ApiError("review_not_found", 404)
        data = _submission_payload()
        result = auth_service.assign_review(user, job_id, data.get("user_id", data.get("email")))
        return jsonify(result)

    @app.get("/api/admin/smtp")
    def api_admin_smtp_get():
        _require_admin()
        return jsonify({"smtp": smtp_store.public(), "language": _resolve_language()})

    @app.put("/api/admin/smtp")
    def api_admin_smtp_save():
        _, lang = _require_admin(csrf=True)
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise ApiError("smtp_config_invalid", 400, language=lang)
        try:
            config = smtp_store.save(data)
        except SmtpConfigError as exc:
            raise ApiError(exc.code, 400, language=lang) from exc
        return jsonify({"message": tr(lang, "smtp.saved"), "smtp": config})

    @app.delete("/api/admin/smtp")
    def api_admin_smtp_disable():
        _, lang = _require_admin(csrf=True)
        return jsonify({"message": tr(lang, "smtp.disabled"), "smtp": smtp_store.disable()})

    @app.post("/api/admin/smtp/test")
    def api_admin_smtp_test():
        _, lang = _require_admin(csrf=True)
        if not smtp_store.is_configured():
            smtp_store.update_check(False, "smtp_not_configured")
            raise ApiError("smtp_not_configured", 400, language=lang)
        notifier = _smtp_test_notifier()
        try:
            if not hasattr(notifier, "test_connection"):
                notifier = EmailNotifier(smtp_store)
            notifier.test_connection()
        except Exception as exc:  # noqa: BLE001 - détail SMTP masqué
            logger.error("Test de connexion SMTP échoué (type=%s).", type(exc).__name__)
            smtp_store.update_check(False, "smtp_connection_failed")
            raise ApiError("smtp_connection_failed", 502, language=lang) from exc
        smtp_store.update_check(True)
        return jsonify({"message": tr(lang, "smtp.test.ok"), "smtp": smtp_store.public()})

    @app.post("/api/admin/smtp/test-email")
    def api_admin_smtp_test_email():
        user, lang = _require_admin(csrf=True)
        data = request.get_json(silent=True)
        recipient = None
        if isinstance(data, dict):
            recipient = data.get("to", data.get("email", data.get("recipient")))
        if recipient is None or (isinstance(recipient, str) and not recipient.strip()):
            recipient = user.get("email")
        if not isinstance(recipient, str) or not is_valid_email(recipient):
            raise ApiError("invalid_email", 400, language=lang)
        if not smtp_store.is_configured():
            smtp_store.update_check(False, "smtp_not_configured")
            raise ApiError("smtp_not_configured", 400, language=lang)
        notifier = _smtp_test_notifier()
        try:
            if not hasattr(notifier, "send_test"):
                notifier = EmailNotifier(smtp_store)
            notifier.send_test(
                to=recipient.strip(),
                language=lang,
                recipient_name=str(user.get("name") or ""),
            )
        except Exception as exc:  # noqa: BLE001 - détail SMTP masqué
            logger.error("Email de test SMTP échoué (type=%s).", type(exc).__name__)
            smtp_store.update_check(False, "smtp_test_failed")
            raise ApiError("smtp_test_failed", 502, language=lang) from exc
        smtp_store.update_check(True)
        return jsonify({"message": tr(lang, "smtp.test.email_sent"), "smtp": smtp_store.public()})

    @app.get("/api/notifications")
    def api_notification_history():
        user, _, _ = _require_auth()
        lang = _resolve_language()
        jobs = auth_service.visible_jobs(user, registry.list_jobs())
        try:
            page = int(request.args.get("page", "1"))
        except (TypeError, ValueError):
            page = 1
        try:
            page_size = int(request.args.get("page_size", "10"))
        except (TypeError, ValueError):
            page_size = 10
        history = build_notification_history(registry, jobs, lang, page=page, page_size=page_size)
        history["language"] = lang
        return jsonify(history)

    def _history_options() -> tuple[dict[str, Any], int, int]:
        filters = {
            key: request.args.get(key, "")
            for key in (
                "repository",
                "project",
                "pr",
                "pr_number",
                "status",
                "result",
                "partial",
                "date_from",
                "date_to",
            )
        }
        raw_page = request.args.get("page", "1")
        raw_size = request.args.get("page_size", "10")
        try:
            page = int(raw_page)
        except (TypeError, ValueError):
            page = 1
        try:
            page_size = int(raw_size)
        except (TypeError, ValueError):
            page_size = 10
        return filters, page, page_size

    def _precheck_failure(
        lang: str, code: str, pr_url: str, owner: str, repository: str, number: int
    ):
        return jsonify(
            {
                "ok": False,
                "ready": False,
                "pr_url": pr_url,
                "repository": {
                    "owner": owner,
                    "repository": repository,
                    "number": number,
                    "full_name": f"{owner}/{repository}",
                },
                "pull_request": None,
                "metadata": None,
                "checks": [
                    {"key": "url_format", "status": "ok"},
                    {"key": "repository_access", "status": "error"},
                    {"key": "pull_request_exists", "status": "unavailable"},
                ],
                "warnings": [],
                "error": {"code": code, "message": tr(lang, f"error.{code}")},
                "language": lang,
            }
        )

    @app.post("/api/reviews/precheck")
    def api_precheck_review():
        user, _, _ = _require_auth(csrf=True)
        data = _submission_payload()
        lang = _resolve_language(data)
        parsed = _parse_submission(data, lang)
        _verified_recipient(user, parsed["notify_email"], lang)
        owner, repository, number = GitHubService.parse_pr_url(parsed["pr_url"])
        token = getattr(settings, "github_token", None) or None
        try:
            timeout = int(getattr(settings, "tool_timeout_seconds", 15) or 15)
            client = GitHubService(token=token, timeout=min(15, timeout))
            pull = client.get_pull_request(owner, repository, number)
        except GitHubServiceError as exc:
            message = str(exc)
            if "Token GitHub invalide" in message:
                code = "github_token_invalid"
            elif "Limite de requêtes" in message:
                code = "github_rate_limited"
            elif "introuvable ou inaccessible" in message or "Accès refusé" in message:
                code = "repository_inaccessible"
            elif "contacter GitHub" in message or "réponse JSON invalide" in message:
                code = "github_unreachable"
            else:
                code = "github_unavailable"
            return _precheck_failure(lang, code, parsed["pr_url"], owner, repository, number)
        except Exception as exc:  # noqa: BLE001 - erreur interne masquée
            logger.error("Pré-contrôle GitHub échoué (type=%s).", type(exc).__name__)
            return _precheck_failure(
                lang, "github_unavailable", parsed["pr_url"], owner, repository, number
            )
        metadata = {
            "owner": owner,
            "repository": repository,
            "number": number,
            "title": str(pull.get("title") or ""),
            "state": str(pull.get("state") or ""),
            "html_url": str(pull.get("html_url") or parsed["pr_url"]),
            "base_branch": str(pull.get("base_branch") or ""),
            "head_branch": str(pull.get("head_branch") or ""),
            "base_repository": pull.get("base_repository"),
            "head_repository": pull.get("head_repository"),
        }
        warnings: list[str] = []
        if metadata["state"] and metadata["state"] != "open":
            warnings.append("pr_not_open")
        smtp_configured = smtp_store.is_configured()
        notification_requested = bool(parsed["notify_email"])
        if notification_requested and not smtp_configured:
            warnings.append("smtp_not_configured")
        return jsonify(
            {
                "ok": True,
                "ready": True,
                "pr_url": parsed["pr_url"],
                "repository": {
                    "owner": owner,
                    "repository": repository,
                    "number": number,
                    "full_name": f"{owner}/{repository}",
                },
                "pull_request": metadata,
                "metadata": metadata,
                "checks": [
                    {"key": "url_format", "status": "ok"},
                    {"key": "repository_access", "status": "ok"},
                    {"key": "pull_request_exists", "status": "ok"},
                ],
                "warnings": warnings,
                "notification": {
                    "requested": notification_requested,
                    "configured": smtp_configured,
                },
                "submission": {
                    "pr_url": parsed["pr_url"],
                    "workspace_name": parsed["workspace_name"],
                    "no_llm": parsed["no_llm"],
                    "run_datasets": parsed["run_datasets"],
                    "max_llm_calls": parsed["max_llm_calls"],
                    "notify_email": parsed["notify_email"],
                },
                "language": lang,
            }
        )

    @app.get("/api/dashboard")
    def api_dashboard():
        user, _, _ = _require_auth()
        lang = _resolve_language()
        jobs = auth_service.visible_jobs(user, registry.list_jobs())
        latest = jobs[0] if jobs else None
        return jsonify(build_dashboard(registry, latest, lang, jobs=jobs))

    @app.post("/api/reviews")
    def api_create_review():
        user, _, _ = _require_auth(csrf=True)
        data = _submission_payload()
        lang = _resolve_language(data)
        parsed = _parse_submission(data, lang)
        _verified_recipient(user, parsed["notify_email"], lang)
        if parsed["notify_email"] and not smtp_store.is_configured():
            raise ApiError("smtp_not_configured", 400, language=lang)
        try:
            scoped_slug = user_scoped_slug(parsed["slug"], int(user["id"]))
        except ValueError as exc:
            raise ApiError("invalid_request", 400, language=lang) from exc
        try:
            job = registry.create(
                pr_url=parsed["pr_url"],
                slug=scoped_slug,
                workspace_name=parsed["workspace_name"],
                no_llm=parsed["no_llm"],
                max_llm_calls=parsed["max_llm_calls"],
                run_datasets=parsed["run_datasets"],
                notify_email=parsed["notify_email"],
                notify_name=user.get("name"),
                language=parsed["language"],
            )
        except JobConflictError as exc:
            raise ApiError("review_conflict", 409, language=lang) from exc
        except ValueError as exc:
            raise ApiError("invalid_request", 400, language=lang) from exc
        except Exception as exc:  # noqa: BLE001 - pas de détail interne exposé
            logger.error("Création de revue API échouée (type=%s).", type(exc).__name__)
            raise ApiError("internal_error", 500, language=lang) from exc
        try:
            auth_service.claim_review(job["id"], int(user["id"]))
        except Exception as exc:  # noqa: BLE001 - propriété indispensable avant démarrage
            registry.update(job["id"], status="error", error=tr(lang, "error.internal_error"))
            logger.error("Attribution de propriété échouée (type=%s).", type(exc).__name__)
            raise ApiError("internal_error", 500, language=lang) from exc
        try:
            job = registry.start(job["id"], runner, dataset_runner)
        except Exception as exc:  # noqa: BLE001 - pas de détail interne exposé
            registry.update(job["id"], status="error", error=tr(lang, "error.internal_error"))
            logger.error("Démarrage de revue API échoué (type=%s).", type(exc).__name__)
            raise ApiError("internal_error", 500, language=lang) from exc
        response = jsonify(
            {
                "id": job["id"],
                "status": job["status"],
                "status_url": f"/api/reviews/{job['id']}/status?lang={lang}",
                "review_url": f"/api/reviews/{job['id']}?lang={lang}",
                "created_at": job.get("created_at"),
                "notification_requested": bool(job.get("notify_email")),
                "language": lang,
            }
        )
        response.status_code = 202
        return response

    @app.get("/api/reviews")
    def api_list_reviews():
        user, _, _ = _require_auth()
        lang = _resolve_language()
        query = request.args.get("q", request.args.get("search", ""))
        if not isinstance(query, str):
            query = ""
        query = query.strip()[:200]
        jobs = auth_service.visible_jobs(user, registry.list_jobs())
        filters, page, page_size = _history_options()
        return jsonify(
            build_history(
                registry,
                lang,
                query or None,
                jobs=jobs,
                filters=filters,
                page=page,
                page_size=page_size,
            )
        )

    @app.get("/api/reviews/<job_id>")
    def api_review_detail(job_id: str):
        user, _, _ = _require_auth()
        lang = _resolve_language()
        job = _authorized_job(job_id, user, lang)
        try:
            presentation = build_review_presentation(registry, job, lang, include_raw=True)
        except Exception as exc:  # noqa: BLE001 - erreur interne masquée
            logger.error("Présentation de %s échouée (type=%s).", job_id, type(exc).__name__)
            raise ApiError("internal_error", 500, language=lang) from exc
        return jsonify(presentation)

    @app.get("/api/reviews/<job_id>/status")
    def api_review_status(job_id: str):
        user, _, _ = _require_auth()
        lang = _resolve_language()
        job = _authorized_job(job_id, user, lang)
        try:
            status_payload = build_status(registry, job, lang)
        except Exception as exc:  # noqa: BLE001 - erreur interne masquée
            logger.error("Statut de %s échoué (type=%s).", job_id, type(exc).__name__)
            raise ApiError("internal_error", 500, language=lang) from exc
        return jsonify(status_payload)

    @app.get("/api/reviews/<job_id>/reports")
    def api_review_reports(job_id: str):
        user, _, _ = _require_auth()
        lang = _resolve_language()
        job = _authorized_job(job_id, user, lang)
        presentation = build_review_presentation(registry, job, lang, include_raw=False)
        reports = []
        for section in presentation["reports"]:
            reports.append(
                {
                    "key": section["key"],
                    "title": section["title"],
                    "description": section["description"],
                    "status": section["status"],
                    "status_label": section["status_label"],
                    "agent_status": section["agent_status"],
                    "agent_status_label": section["agent_status_label"],
                    "partial": section["partial"],
                    "summary": section["summary"],
                    "counts": section["counts"],
                    "status_counts": section["status_counts"],
                    "counts_scope": section["counts_scope"],
                    "global_counts": section["global_counts"],
                    "coverage": section["coverage"],
                    "derived": bool(section.get("derived")),
                    "findings_count": len(section["findings"]),
                    "files_count": len(section["files"]),
                    "recommendations_count": len(section["recommendations"]),
                    "downloads": section["downloads"],
                }
            )
        return jsonify(
            {
                "review_id": job_id,
                "project_name": presentation["project_name"],
                "status": presentation["status"],
                "status_label": presentation["status_label"],
                "reports": reports,
                "coverage": presentation["coverage"],
                "distributions": presentation["distributions"],
                "downloads": presentation["downloads"],
                "language": lang,
            }
        )

    @app.get("/api/reviews/<job_id>/reports/<report_type>")
    def api_review_report(job_id: str, report_type: str):
        user, _, _ = _require_auth()
        _check_job_id(job_id)
        if report_type not in (*REPORT_NAMES, "global"):
            raise ApiError("invalid_report_type", 400)
        job = _authorized_job(job_id, user)
        if report_type == "global":
            presentation = build_review_presentation(
                registry, job, _resolve_language(), include_raw=False
            )
            section = next(
                (item for item in presentation["reports"] if item["key"] == "global"),
                None,
            )
            if section is None or section["status"] in ("missing", "error"):
                raise ApiError("report_not_available", 404)
            return jsonify(
                {
                    "review_id": job_id,
                    "type": "global",
                    "available": True,
                    "report": section,
                }
            )
        path = registry.report_file(job_id, report_type)
        if path is None:
            raise ApiError("report_not_available", 404)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ApiError("report_unreadable", 422) from exc
        return jsonify(
            {
                "review_id": job_id,
                "type": report_type,
                "available": True,
                "report": mask_finding_payload(data),
            }
        )

    @app.get("/api/reviews/<job_id>/reports/<report_type>/pdf")
    def api_review_report_pdf(job_id: str, report_type: str):
        user, _, _ = _require_auth()
        _check_job_id(job_id)
        if report_type not in PDF_SECTION_TYPES:
            raise ApiError("invalid_report_type", 400)
        lang = _resolve_language()
        job = _authorized_job(job_id, user, lang)
        if not PDF_AVAILABLE:
            raise ApiError("pdf_unavailable", 503, language=lang)
        presentation = build_review_presentation(registry, job, lang, include_raw=False)
        if report_type != "full":
            section = next(
                (item for item in presentation["reports"] if item["key"] == report_type),
                None,
            )
            if section is None or section["status"] == "missing":
                raise ApiError("report_not_available", 404, language=lang)
            if section["status"] == "error":
                raise ApiError("report_unreadable", 422, language=lang)
        elif not any(report["status"] == "available" for report in presentation["reports"]):
            raise ApiError("report_not_available", 404, language=lang)
        try:
            pdf_bytes = generate_pdf(presentation, lang, report_type)
        except PdfSectionError as exc:
            raise ApiError("invalid_report_type", 400, language=lang) from exc
        except PdfUnavailableError as exc:
            raise ApiError("pdf_unavailable", 503, language=lang) from exc
        except Exception as exc:  # noqa: BLE001 - erreur interne masquée
            logger.error("PDF %s/%s échoué (type=%s).", job_id, report_type, type(exc).__name__)
            raise ApiError("internal_error", 500, language=lang) from exc
        slug = _filename_part(job.get("slug"), "review")
        filename = f"codeguard_{slug}_{report_type}_{lang}.pdf"
        inline = request.args.get("inline") in ("1", "true", "yes")
        return send_file(
            io.BytesIO(pdf_bytes),
            mimetype="application/pdf",
            as_attachment=not inline,
            download_name=filename,
        )

    @app.get("/api/reviews/<job_id>/download")
    def api_review_download(job_id: str):
        user, _, _ = _require_auth()
        _check_job_id(job_id)
        job = _authorized_job(job_id, user)
        report_type = request.args.get("type") or request.args.get("report")
        slug = _filename_part(job.get("slug"), "review")
        if report_type:
            if report_type not in (*REPORT_NAMES, "global"):
                raise ApiError("invalid_report_type", 400)
            if report_type == "global":
                presentation = build_review_presentation(
                    registry, job, _resolve_language(), include_raw=False
                )
                section = next(
                    (item for item in presentation["reports"] if item["key"] == "global"),
                    None,
                )
                if section is None or section["status"] in ("missing", "error"):
                    raise ApiError("report_not_available", 404)
                payload = {
                    "review_id": job_id,
                    "type": "global",
                    "available": True,
                    "report": section,
                }
                data = json.dumps(payload, ensure_ascii=False, indent=2, default=str).encode(
                    "utf-8"
                )
                return send_file(
                    io.BytesIO(data),
                    mimetype="application/json",
                    as_attachment=True,
                    download_name=f"global_{slug}.json",
                )
            path = registry.report_file(job_id, report_type)
            if path is None:
                raise ApiError("report_not_available", 404)
            try:
                data = _json_file_bytes(path)
            except (OSError, ValueError) as exc:
                raise ApiError("report_unreadable", 422) from exc
            return send_file(
                io.BytesIO(data),
                mimetype="application/json",
                as_attachment=True,
                download_name=f"{report_type}_{slug}.json",
            )
        archive = io.BytesIO()
        added = 0
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
            presentation = build_review_presentation(
                registry, job, _resolve_language(), include_raw=False
            )
            global_section = next(
                (item for item in presentation["reports"] if item["key"] == "global"),
                None,
            )
            if global_section is not None and global_section["status"] not in (
                "missing",
                "error",
            ):
                global_payload = {
                    "review_id": job_id,
                    "type": "global",
                    "available": True,
                    "report": global_section,
                }
                bundle.writestr(
                    f"global_{slug}.json",
                    json.dumps(global_payload, ensure_ascii=False, indent=2, default=str).encode(
                        "utf-8"
                    ),
                )
                added += 1
            for name in REPORT_ORDER:
                path = registry.report_file(job_id, name)
                if path is None:
                    continue
                try:
                    data = _json_file_bytes(path)
                except (OSError, ValueError):
                    continue
                bundle.writestr(f"{name}_{slug}.json", data)
                added += 1
        if added == 0:
            raise ApiError("report_not_available", 404)
        archive.seek(0)
        return send_file(
            archive,
            mimetype="application/zip",
            as_attachment=True,
            download_name=f"codeguard_{slug}_reports.zip",
        )

    @app.get("/api/benchmarks")
    def api_benchmarks():
        user, _, _ = _require_auth()
        lang = _resolve_language()
        try:
            allowed, owners, visible_jobs = _benchmark_scope(user)
            view = build_synthesis_view(
                eval_root,
                allowed_report_ids=allowed,
                report_owners=owners,
                jobs=visible_jobs,
            )
        except Exception as exc:  # noqa: BLE001 - lecture en lecture seule
            logger.error("Lecture benchmarks échouée (type=%s).", type(exc).__name__)
            raise ApiError("internal_error", 500, language=lang) from exc
        payload = {
            "cards": view.get("cards", []),
            "errors": view.get("errors", []),
            "tasks": view.get("tasks", []),
            "categories": view.get("categories", []),
            "category_order": view.get("category_order", []),
            "category_defs": view.get("category_defs", {}),
            "global_stats": view.get("global_stats", {}),
            "status_taxonomy": view.get("status_taxonomy", []),
            "has_data": bool(view.get("has_data")),
            "note": tr(lang, "note.dataset_independent"),
            "language": lang,
        }
        return jsonify(sanitize_public_payload(payload))

    @app.get("/api/benchmarks/compare/<task>/<left_report>/<right_report>")
    def api_benchmarks_compare(task: str, left_report: str, right_report: str):
        user, _, _ = _require_auth()
        if task not in TASK_TITLES:
            raise ApiError("not_found", 404)
        lang = _resolve_language()
        try:
            allowed, owners, _ = _benchmark_scope(user)
            if not (
                is_report_allowed(left_report, user, report_owners=owners)
                and is_report_allowed(right_report, user, report_owners=owners)
                and left_report in allowed
                and right_report in allowed
            ):
                raise ApiError("not_found", 404, language=lang)
            left = build_task_view(
                eval_root,
                task,
                left_report,
                allowed_report_ids=allowed,
                report_owners=owners,
            )
            right = build_task_view(
                eval_root,
                task,
                right_report,
                allowed_report_ids=allowed,
                report_owners=owners,
            )
        except ApiError:
            raise
        except (BenchmarkAccessError, FileNotFoundError) as exc:
            raise ApiError("not_found", 404, language=lang) from exc
        except Exception as exc:  # noqa: BLE001 - lecture en lecture seule
            logger.error("Comparaison benchmarks échouée (type=%s).", type(exc).__name__)
            raise ApiError("internal_error", 500, language=lang) from exc
        if left.get("status") == "missing" or right.get("status") == "missing":
            raise ApiError("not_found", 404, language=lang)
        result = compare_views(left, right)
        result["language"] = lang
        return jsonify(sanitize_public_payload(result))

    @app.get("/api/benchmarks/<task>")
    def api_benchmarks_task(task: str):
        user, _, _ = _require_auth()
        if task not in TASK_TITLES:
            raise ApiError("not_found", 404)
        lang = _resolve_language()
        try:
            allowed, owners, _ = _benchmark_scope(user)
            view = build_task_view(
                eval_root, task, allowed_report_ids=allowed, report_owners=owners
            )
        except BenchmarkAccessError as exc:
            raise ApiError("not_found", 404, language=lang) from exc
        except Exception as exc:  # noqa: BLE001 - lecture en lecture seule
            logger.error("Lecture benchmark %s échouée (type=%s).", task, type(exc).__name__)
            raise ApiError("internal_error", 500, language=lang) from exc
        view = dict(view)
        view["language"] = lang
        view["note"] = tr(lang, "note.dataset_independent")
        return jsonify(sanitize_public_payload(view))

    @app.get("/api/benchmarks/<task>/<report_id>")
    def api_benchmarks_report(task: str, report_id: str):
        user, _, _ = _require_auth()
        if task not in TASK_TITLES:
            raise ApiError("not_found", 404)
        lang = _resolve_language()
        try:
            allowed, owners, _ = _benchmark_scope(user)
            if not (
                is_report_allowed(report_id, user, report_owners=owners) and report_id in allowed
            ):
                raise ApiError("not_found", 404, language=lang)
            view = build_task_view(
                eval_root,
                task,
                report_id,
                allowed_report_ids=allowed,
                report_owners=owners,
            )
        except ApiError:
            raise
        except (BenchmarkAccessError, FileNotFoundError) as exc:
            raise ApiError("not_found", 404, language=lang) from exc
        except Exception as exc:  # noqa: BLE001 - lecture en lecture seule
            logger.error("Lecture benchmark %s échouée (type=%s).", task, type(exc).__name__)
            raise ApiError("internal_error", 500, language=lang) from exc
        if view.get("status") == "missing":
            raise ApiError("not_found", 404, language=lang)
        view = dict(view)
        view["language"] = lang
        view["note"] = tr(lang, "note.dataset_independent")
        return jsonify(sanitize_public_payload(view))

    @app.get("/api/benchmarks/<task>/<report_id>/instance/<int:index>")
    def api_benchmarks_instance(task: str, report_id: str, index: int):
        user, _, _ = _require_auth()
        if task not in TASK_TITLES:
            raise ApiError("not_found", 404)
        lang = _resolve_language()
        try:
            allowed, owners, _ = _benchmark_scope(user)
            if not (
                is_report_allowed(report_id, user, report_owners=owners) and report_id in allowed
            ):
                raise ApiError("not_found", 404, language=lang)
            detail = build_instance_view(
                eval_root,
                task,
                report_id,
                index,
                allowed_report_ids=allowed,
                report_owners=owners,
            )
        except ApiError:
            raise
        except (BenchmarkAccessError, FileNotFoundError) as exc:
            raise ApiError("not_found", 404, language=lang) from exc
        except Exception as exc:  # noqa: BLE001 - lecture en lecture seule
            logger.error("Lecture instance benchmark échouée (type=%s).", type(exc).__name__)
            raise ApiError("internal_error", 500, language=lang) from exc
        if detail is None:
            raise ApiError("not_found", 404, language=lang)
        detail = dict(detail)
        detail["language"] = lang
        return jsonify(sanitize_public_payload(detail))

    # Références conservées pour les tests/extension sans exposer de secret.
    app.extensions["api_registered"] = True
    app.extensions["api_runner"] = runner
    app.extensions["api_dataset_runner"] = dataset_runner
    app.extensions["api_auth_service"] = auth_service
