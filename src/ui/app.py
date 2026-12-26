"""Application Flask de revue de code multi-agents (factory testable)."""

from __future__ import annotations

import hmac
import json
import re
from pathlib import Path
from typing import Any

from config.settings import Settings
from flask import (
    Flask,
    abort,
    redirect,
    render_template,
    request,
    send_file,
    url_for,
)

from src.core.redaction import mask_secrets
from src.services.github_service import GitHubService
from src.ui.api import error_response, register_api
from src.ui.auth import AuthService
from src.ui.benchmarks import (
    TASK_TITLES,
    BenchmarkAccessError,
    build_agents_view,
    build_history_view,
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
from src.ui.jobs import REPORT_NAMES, JobConflictError, JobRegistry, user_scoped_slug
from src.ui.notifications import EmailNotifier, SmtpConfigStore

WORKSPACE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")
MAX_FORM_BYTES = 256 * 1024
MAX_LLM_CALLS_LIMIT = 10000


def _default_runner(**kwargs: Any) -> dict[str, Any]:
    from src.orchestration.workflow import run_full_review

    return run_full_review(**kwargs)


def _slug_for(owner: str, repository: str, number: int) -> str:
    raw = f"{owner}_{repository}_{number}".lower()
    if ".." in raw or not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,180}", raw):
        raise ValueError("Propriétaire ou dépôt GitHub invalide.")
    return raw


def _validate_submission(form) -> tuple[dict[str, Any], list[str]]:
    values = {
        "pr_url": (form.get("pr_url") or "").strip(),
        "workspace_name": (form.get("workspace_name") or "").strip() or None,
        "no_llm": form.get("no_llm") in ("1", "on", "true", "yes"),
        "run_datasets": form.get("run_datasets") in ("1", "on", "true", "yes"),
        "max_llm_calls": (form.get("max_llm_calls") or "").strip(),
    }
    errors: list[str] = []
    owner = repository = None
    number = None
    if not values["pr_url"]:
        errors.append("L'URL de la Pull Request est obligatoire.")
    else:
        try:
            owner, repository, number = GitHubService.parse_pr_url(values["pr_url"])
            _slug_for(owner, repository, number)
        except ValueError as exc:
            errors.append(str(exc))
    workspace = values["workspace_name"]
    if workspace is not None:
        if ".." in workspace or not WORKSPACE_RE.fullmatch(workspace):
            errors.append(
                "Le nom du workspace doit contenir uniquement lettres, chiffres, '.', '_' ou '-', "
                "sans '..' (80 caractères maximum)."
            )
    raw_budget = values["max_llm_calls"]
    budget: int | None = None
    if raw_budget:
        if not re.fullmatch(r"\d+", raw_budget):
            errors.append("Le budget LLM doit être un entier positif.")
        else:
            budget = int(raw_budget)
            if budget < 1 or budget > MAX_LLM_CALLS_LIMIT:
                errors.append(f"Le budget LLM doit être compris entre 1 et {MAX_LLM_CALLS_LIMIT}.")
    slug = None
    if not errors and owner is not None and repository is not None and number is not None:
        slug = _slug_for(owner, repository, number)
    data = {
        "pr_url": values["pr_url"],
        "workspace_name": workspace,
        "no_llm": values["no_llm"],
        "run_datasets": values["run_datasets"],
        "max_llm_calls": budget,
        "slug": slug,
    }
    return data, errors


def create_app(
    settings: Any | None = None,
    runner: Any | None = None,
    dataset_runner: Any | None = None,
    notifier: Any | None = None,
    auth_service: AuthService | None = None,
    reset_mailer=None,
) -> Flask:
    """Construit l'application Flask ; les runners permettent d'injecter des moteurs en test."""
    settings = settings or Settings()
    app = Flask(__name__, template_folder="templates", static_folder="static")
    app.config.update(
        MAX_CONTENT_LENGTH=MAX_FORM_BYTES,
        DEBUG=False,
        TESTING=False,
    )
    smtp_store = SmtpConfigStore(settings)
    selected_notifier = notifier if notifier is not None else EmailNotifier(smtp_store)
    registry = JobRegistry(getattr(settings, "reports_dir", "reports"), notifier=selected_notifier)
    selected_runner = runner or _default_runner
    app.extensions["job_registry"] = registry
    app.extensions["review_runner"] = selected_runner
    app.extensions["notifier"] = selected_notifier
    app.extensions["smtp_config_store"] = smtp_store
    app.config["UI_SETTINGS"] = settings
    if auth_service is None:
        reset_delivery_configured = None
        if reset_mailer is None:
            reset_seconds = int(getattr(settings, "auth_reset_token_ttl_seconds", 1800))
            reset_minutes = max(1, reset_seconds // 60)

            def _smtp_reset_mailer(to: str, token: str, language: str) -> None:
                if not hasattr(selected_notifier, "send_password_reset"):
                    raise RuntimeError("Service de réinitialisation indisponible.")
                selected_notifier.send_password_reset(
                    to=to,
                    language=language,
                    token=token,
                    expires_minutes=reset_minutes,
                )

            reset_mailer = _smtp_reset_mailer
            reset_delivery_configured = smtp_store.is_configured
        auth_service = AuthService(
            settings,
            reset_mailer=reset_mailer,
            reset_delivery_configured=reset_delivery_configured,
        )
    app.extensions["auth_service"] = auth_service
    eval_dir = getattr(settings, "eval_dir", None)
    reports_dir = Path(getattr(settings, "reports_dir", "reports"))
    eval_root = Path(eval_dir) if eval_dir else reports_dir / "eval"
    app.extensions["benchmark_eval_dir"] = eval_root
    if dataset_runner is None and bool(getattr(settings, "dataset_pipeline_enabled", False)):
        from src.pipeline.dataset_suite import DatasetSuiteRunner

        dataset_runner = DatasetSuiteRunner(settings, eval_dir=eval_root)
    app.extensions["dataset_runner"] = dataset_runner

    raw_origins = getattr(
        settings,
        "cors_allowed_origins",
        "http://localhost:5173,http://127.0.0.1:5173",
    )
    origins = [item.strip() for item in str(raw_origins or "").split(",") if item.strip()]
    if not origins:
        origins = ["http://localhost:5173", "http://127.0.0.1:5173"]
    try:
        from flask_cors import CORS

        CORS(
            app,
            resources={r"/api/*": {"origins": origins}},
            methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=["Content-Type", "Accept", "Accept-Language", "X-CSRF-Token"],
            expose_headers=["Content-Disposition"],
            supports_credentials=True,
            max_age=600,
        )
    except ImportError:
        pass

    @app.after_request
    def _security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'self'; img-src 'self' data:; "
            "base-uri 'self'; form-action 'self'; frame-ancestors 'none'",
        )
        return response

    def _legacy_state():
        token = request.cookies.get(auth_service.cookie_name)
        return auth_service.authenticate(token), token

    def _legacy_benchmark_scope(user: dict[str, Any]):
        jobs = registry.list_jobs()
        ownership = auth_service.ownership_map()
        owners = ownership_from_jobs(jobs, ownership)
        allowed = visible_report_ids(eval_root, user, jobs=jobs, ownership=ownership)
        visible = auth_service.visible_jobs(user, jobs)
        return allowed, owners, visible

    def _legacy_auth_required():
        return (
            render_template(
                "base.html",
                page_title="Authentification requise",
                standalone_message=(
                    "Connectez-vous via l'interface CodeGuard AI pour accéder à cette page."
                ),
            ),
            401,
        )

    def _legacy_csrf_ok(session: dict[str, Any]) -> bool:
        supplied = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token", "")
        expected = str(session.get("csrf_token") or "")
        return bool(supplied and expected) and hmac.compare_digest(str(supplied), expected)

    def _render_index(
        *,
        error: str | None = None,
        form=None,
        reviews_only: bool = False,
        status: int = 200,
        user: dict[str, Any] | None = None,
        csrf_token: str | None = None,
    ):
        jobs = (
            auth_service.visible_jobs(
                user, registry.list_jobs(), include_unowned_for_admin=user.get("role") == "admin"
            )
            if user is not None
            else []
        )
        return (
            render_template(
                "index.html",
                jobs=jobs,
                error=mask_secrets(error) if error else None,
                form=form or {},
                reviews_only=reviews_only,
                user=user,
                csrf_token=csrf_token or "",
            ),
            status,
        )

    @app.get("/")
    def index():
        state, _ = _legacy_state()
        if state is None:
            return _legacy_auth_required()
        return _render_index(user=state["user"], csrf_token=state["session"]["csrf_token"])

    @app.get("/reviews")
    def reviews():
        state, _ = _legacy_state()
        if state is None:
            return _legacy_auth_required()
        return _render_index(
            reviews_only=True,
            user=state["user"],
            csrf_token=state["session"]["csrf_token"],
        )

    @app.post("/reviews")
    def create_review():
        state, _ = _legacy_state()
        if state is None:
            return _legacy_auth_required()
        user = state["user"]
        session = state["session"]
        csrf_token = session["csrf_token"]
        if not _legacy_csrf_ok(session):
            return _render_index(
                error="Jeton CSRF absent ou invalide. Rechargez la page puis réessayez.",
                user=user,
                csrf_token=csrf_token,
                status=403,
            )
        data, errors = _validate_submission(request.form)
        form = {
            "pr_url": data["pr_url"],
            "workspace_name": data["workspace_name"] or "",
            "max_llm_calls": request.form.get("max_llm_calls") or "",
            "no_llm": data["no_llm"],
            "run_datasets": data["run_datasets"],
        }
        if errors:
            return _render_index(
                error=" ".join(errors),
                form=form,
                user=user,
                csrf_token=csrf_token,
                status=400,
            )
        try:
            scoped_slug = user_scoped_slug(data["slug"], int(user["id"]))
            job = registry.create(
                pr_url=data["pr_url"],
                slug=scoped_slug,
                workspace_name=data["workspace_name"],
                no_llm=data["no_llm"],
                max_llm_calls=data["max_llm_calls"],
                run_datasets=data["run_datasets"],
                language=state["preferences"]["language"],
            )
        except JobConflictError as exc:
            return _render_index(
                error=str(exc), form=form, user=user, csrf_token=csrf_token, status=409
            )
        except ValueError as exc:
            return _render_index(
                error=str(exc), form=form, user=user, csrf_token=csrf_token, status=400
            )
        try:
            auth_service.claim_review(job["id"], int(user["id"]))
            job = registry.start(job["id"], selected_runner, dataset_runner)
        except Exception:  # noqa: BLE001 - erreur interne masquée
            registry.update(job["id"], status="error", error="Attribution ou démarrage impossible.")
            return _render_index(
                error="Impossible de démarrer la revue pour ce compte.",
                form=form,
                user=user,
                csrf_token=csrf_token,
                status=500,
            )
        return redirect(url_for("review_detail", job_id=job["id"]), code=303)

    def _legacy_job(job_id: str, user: dict[str, Any]) -> dict[str, Any]:
        job = registry.get(job_id)
        if job is None or not auth_service.can_access_review(user, job_id):
            abort(404)
        return job

    @app.get("/reviews/<job_id>")
    def review_detail(job_id: str):
        state, _ = _legacy_state()
        if state is None:
            return _legacy_auth_required()
        job = _legacy_job(job_id, state["user"])
        available = {name: registry.report_file(job_id, name) is not None for name in REPORT_NAMES}
        return render_template(
            "job.html",
            job=job,
            available=available,
            dataset_limit=getattr(settings, "dataset_pipeline_limit", None),
        )

    @app.get("/reviews/<job_id>/report")
    def review_report(job_id: str):
        state, _ = _legacy_state()
        if state is None:
            return _legacy_auth_required()
        job = _legacy_job(job_id, state["user"])
        report_path = registry.report_file(job_id, "synthesis")
        report = None
        report_json = ""
        message = None
        if report_path is None:
            message = "Le rapport consolidé n'est pas disponible pour cette revue."
        else:
            try:
                report = json.loads(report_path.read_text(encoding="utf-8"))
                report_json = json.dumps(report, ensure_ascii=False, indent=2, default=str)
            except (OSError, ValueError):
                message = "Le rapport consolidé est illisible ou corrompu."
                report = None
        return render_template(
            "report.html",
            job=job,
            report=report if isinstance(report, dict) else None,
            report_json=report_json,
            message=message,
            available={
                name: registry.report_file(job_id, name) is not None for name in REPORT_NAMES
            },
        )

    @app.get("/reviews/<job_id>/download/<path:name>")
    def review_download(job_id: str, name: str):
        state, _ = _legacy_state()
        if state is None:
            return _legacy_auth_required()
        if name not in REPORT_NAMES:
            abort(404)
        job = _legacy_job(job_id, state["user"])
        path = registry.report_file(job_id, name)
        if path is None:
            abort(404)
        return send_file(
            path,
            mimetype="application/json",
            as_attachment=True,
            download_name=f"{name}_{job['slug']}.json",
        )

    @app.get("/benchmarks")
    def benchmarks():
        state, _ = _legacy_state()
        if state is None:
            return _legacy_auth_required()
        allowed, owners, visible = _legacy_benchmark_scope(state["user"])
        view = build_synthesis_view(
            eval_root,
            allowed_report_ids=allowed,
            report_owners=owners,
            jobs=visible,
        )
        return render_template("benchmark_synthesis.html", **sanitize_public_payload(view))

    @app.get("/benchmarks/agents")
    def benchmark_agents():
        state, _ = _legacy_state()
        if state is None:
            return _legacy_auth_required()
        allowed, _, _ = _legacy_benchmark_scope(state["user"])
        view = build_agents_view(eval_root, allowed_report_ids=allowed)
        return render_template("benchmark_agents.html", **sanitize_public_payload(view))

    @app.get("/benchmarks/history")
    def benchmark_history():
        state, _ = _legacy_state()
        if state is None:
            return _legacy_auth_required()
        allowed, _, visible = _legacy_benchmark_scope(state["user"])
        view = build_history_view(eval_root, visible, allowed_report_ids=allowed)
        return render_template("benchmark_history.html", **sanitize_public_payload(view))

    @app.get("/benchmarks/<task>")
    def benchmark_task(task: str):
        state, _ = _legacy_state()
        if state is None:
            return _legacy_auth_required()
        if task not in TASK_TITLES:
            abort(404)
        allowed, owners, _ = _legacy_benchmark_scope(state["user"])
        view = build_task_view(eval_root, task, allowed_report_ids=allowed, report_owners=owners)
        view = sanitize_public_payload(view)
        return render_template(
            "benchmark_task.html", view=view, selected_report=view.get("selected_report")
        )

    @app.get("/benchmarks/<task>/<report_id>")
    def benchmark_report(task: str, report_id: str):
        state, _ = _legacy_state()
        if state is None:
            return _legacy_auth_required()
        if task not in TASK_TITLES:
            abort(404)
        allowed, owners, _ = _legacy_benchmark_scope(state["user"])
        if not (
            is_report_allowed(report_id, state["user"], report_owners=owners)
            and report_id in allowed
        ):
            abort(404)
        try:
            view = build_task_view(
                eval_root,
                task,
                report_id,
                allowed_report_ids=allowed,
                report_owners=owners,
            )
        except BenchmarkAccessError:
            abort(404)
        if view["status"] == "missing":
            abort(404)
        view = sanitize_public_payload(view)
        return render_template(
            "benchmark_task.html", view=view, selected_report=view.get("selected_report")
        )

    @app.get("/benchmarks/<task>/<report_id>/instance/<int:index>")
    def benchmark_instance(task: str, report_id: str, index: int):
        state, _ = _legacy_state()
        if state is None:
            return _legacy_auth_required()
        if task not in TASK_TITLES:
            abort(404)
        allowed, owners, _ = _legacy_benchmark_scope(state["user"])
        if not (
            is_report_allowed(report_id, state["user"], report_owners=owners)
            and report_id in allowed
        ):
            abort(404)
        try:
            detail = build_instance_view(
                eval_root,
                task,
                report_id,
                index,
                allowed_report_ids=allowed,
                report_owners=owners,
            )
        except BenchmarkAccessError:
            abort(404)
        if detail is None:
            abort(404)
        detail = sanitize_public_payload(detail)
        return render_template("benchmark_instance.html", detail=detail)

    register_api(
        app,
        registry=registry,
        settings=settings,
        runner=selected_runner,
        dataset_runner=dataset_runner,
        auth_service=auth_service,
    )

    @app.errorhandler(404)
    def not_found(_error):
        if request.path.startswith("/api/"):
            return error_response("not_found", 404)
        return render_template("base.html", page_title="Introuvable"), 404

    @app.errorhandler(405)
    def method_not_allowed(_error):
        if request.path.startswith("/api/"):
            return error_response("method_not_allowed", 405)
        return (
            render_template(
                "base.html",
                page_title="Méthode non autorisée",
                standalone_message="Méthode HTTP non autorisée.",
            ),
            405,
        )

    @app.errorhandler(413)
    def too_large(_error):
        if request.path.startswith("/api/"):
            return error_response("too_large", 413)
        return (
            render_template(
                "base.html",
                page_title="Requête trop volumineuse",
                standalone_message="Formulaire trop volumineux.",
            ),
            413,
        )

    @app.errorhandler(500)
    def internal_error(_error):
        if request.path.startswith("/api/"):
            return error_response("internal_error", 500)
        return render_template("base.html", page_title="Erreur interne"), 500

    return app
