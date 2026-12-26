"""Registre persistant et thread-safe des jobs de revue de l'interface Flask."""

from __future__ import annotations

import inspect
import json
import logging
import re
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from src.core.redaction import mask_secrets
from src.ui.messages import normalize_language

logger = logging.getLogger(__name__)

REPORT_NAMES = ("dependency", "debt", "security", "synthesis")
TERMINAL_STATUSES = ("done", "error")
ACTIVE_STATUSES = ("queued", "running")
DATASET_STATUSES = (
    "disabled",
    "pending",
    "queued",
    "running",
    "done",
    "partial",
    "error",
    "skipped",
    "unavailable",
)
DATASET_TASK_STATUSES = ("pending", "running", "done", "error", "unavailable", "skipped")
NOTIFICATION_STATUSES = ("disabled", "pending", "sending", "sent", "failed", "skipped")
_TASK_KINDS = {"cls", "msg", "ref", "swebench"}

_SAFE_SLUG = re.compile(r"^[a-z0-9][a-z0-9._-]{0,180}$")
_REPORT_ID = re.compile(r"^[a-z0-9][a-z0-9._-]{0,79}$")


class JobConflictError(RuntimeError):
    """Une revue est déjà en cours pour cette Pull Request."""


def _now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _callable_accepts_kwarg(func: Any, name: str) -> bool:
    try:
        params = inspect.signature(func).parameters.values()
    except (TypeError, ValueError):
        return False
    return any(
        param.name == name or param.kind is inspect.Parameter.VAR_KEYWORD
        for param in params
    )


def _slug_from_parts(owner: str, repository: str, number: int) -> str:
    raw = f"{owner}_{repository}_{number}".lower()
    if not _SAFE_SLUG.fullmatch(raw) or ".." in raw:
        raise ValueError("Propriétaire ou dépôt GitHub invalide pour un identifiant de revue.")
    return raw


def user_scoped_slug(base_slug: str, user_id: int) -> str:
    """Répertoire de job propre à l'utilisateur pour une même PR."""
    if not isinstance(base_slug, str) or not _SAFE_SLUG.fullmatch(base_slug) or ".." in base_slug:
        raise ValueError("Identifiant de revue invalide.")
    uid = int(user_id)
    if uid < 1:
        raise ValueError("Identifiant utilisateur invalide.")
    suffix = f"-u{uid}"
    trim_length = max(1, 180 - len(suffix))
    trimmed = base_slug[:trim_length].rstrip("._-") or "review"
    candidate = f"{trimmed}{suffix}"
    if not _SAFE_SLUG.fullmatch(candidate) or ".." in candidate:
        raise ValueError("Identifiant de revue utilisateur invalide.")
    return candidate


def _safe_error(exc: Exception) -> str:
    message = mask_secrets(str(exc))
    text = f"{type(exc).__name__}: {message}"
    return text[:500]


def _safe_text(value: Any, limit: int) -> str | None:
    if value is None:
        return None
    text = mask_secrets(str(value))
    return text[:limit] if text else None


def _sanitize_dataset_tasks(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    tasks: list[dict[str, Any]] = []
    for item in value:
        if not isinstance(item, dict):
            continue
        status = item.get("status")
        if status not in DATASET_TASK_STATUSES:
            status = "error"
        task = item.get("task")
        if task not in _TASK_KINDS:
            task = None
        report_id = item.get("report_id")
        if (
            not isinstance(report_id, str)
            or ".." in report_id
            or not _REPORT_ID.fullmatch(report_id)
        ):
            report_id = None
        duration = item.get("duration_seconds")
        try:
            duration = float(duration) if duration is not None else None
        except (TypeError, ValueError):
            duration = None
        key = _safe_text(item.get("key"), 48) or ""
        label = _safe_text(item.get("label"), 120) or ""
        tasks.append(
            {
                "key": key,
                "task": task,
                "label": label,
                "status": status,
                "report_id": report_id,
                "reason": _safe_text(item.get("reason"), 500),
                "note": _safe_text(item.get("note"), 500),
                "duration_seconds": duration,
            }
        )
    return tasks


class JobRegistry:
    """Registre en mémoire doublé d'une persistance `{reports_dir}/{slug}/job.json`."""

    def __init__(self, reports_dir: str | Path, notifier=None) -> None:
        self.reports_dir = Path(reports_dir).resolve()
        self.reports_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._jobs: dict[str, dict[str, Any]] = {}
        self._started: set[str] = set()
        self.notifier = notifier
        self.load_persisted()

    # ------------------------------------------------------------------ persistance
    def _job_dir(self, job: dict[str, Any]) -> Path:
        slug = job.get("slug")
        if not isinstance(slug, str) or not _SAFE_SLUG.fullmatch(slug) or ".." in slug:
            raise ValueError("Identifiant de dossier de job invalide.")
        job_dir = (self.reports_dir / slug).resolve()
        if not job_dir.is_relative_to(self.reports_dir):
            raise ValueError("Dossier de job hors du dossier des rapports.")
        return job_dir

    def _persist(self, job: dict[str, Any]) -> None:
        job_dir = self._job_dir(job)
        job_dir.mkdir(parents=True, exist_ok=True)
        target = job_dir / "job.json"
        tmp = job_dir / f".job.{job['id']}.tmp"
        payload = {key: value for key, value in job.items() if not key.startswith("_")}
        tmp.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
        )
        tmp.replace(target)

    def _normalize_loaded(self, data: dict[str, Any], entry_name: str) -> dict[str, Any] | None:
        job_id = data.get("id")
        if not isinstance(job_id, str) or not job_id.strip():
            return None
        slug = data.get("slug") if isinstance(data.get("slug"), str) else entry_name
        if not _SAFE_SLUG.fullmatch(str(slug)) or ".." in str(slug):
            return None
        status = data.get("status")
        if status not in ("queued", "running", "done", "error"):
            status = "error"
            data.setdefault(
                "error", "Statut de job inconnu lors du chargement : état incohérent."
            )
        report_paths = data.get("report_paths")
        if not isinstance(report_paths, dict):
            report_paths = {}
        degraded = data.get("degraded_agents")
        if not isinstance(degraded, list):
            degraded = []
        run_datasets = bool(data.get("run_datasets", False))
        dataset_status = data.get("dataset_status")
        if dataset_status not in DATASET_STATUSES:
            dataset_status = "disabled" if not run_datasets else "error"
        pipeline_stage = data.get("pipeline_stage")
        if not isinstance(pipeline_stage, str):
            pipeline_stage = None
        notify_email = data.get("notify_email")
        if not isinstance(notify_email, str) or not notify_email.strip():
            notify_email = None
        notify_name = _safe_text(data.get("notify_name"), 100) or None
        notification_status = data.get("notification_status")
        if notification_status not in NOTIFICATION_STATUSES:
            notification_status = "pending" if notify_email else "disabled"
        if not notify_email:
            notification_status = "disabled"
        notification_language = normalize_language(
            data.get("notification_language")
            if isinstance(data.get("notification_language"), str)
            else "fr"
        )
        job = {
            "id": job_id,
            "status": status,
            "created_at": data.get("created_at") or _now_iso(),
            "started_at": data.get("started_at"),
            "finished_at": data.get("finished_at"),
            "pr_url": data.get("pr_url") or "",
            "workspace_name": data.get("workspace_name"),
            "no_llm": bool(data.get("no_llm", False)),
            "max_llm_calls": data.get("max_llm_calls"),
            "slug": slug,
            "error": data.get("error"),
            "report_paths": report_paths,
            "degraded_agents": [str(item) for item in degraded],
            "llm_calls": data.get("llm_calls"),
            "progress": data.get("progress", 0 if status == "queued" else 100),
            "run_datasets": run_datasets,
            "dataset_status": dataset_status,
            "dataset_tasks": _sanitize_dataset_tasks(data.get("dataset_tasks")),
            "dataset_error": _safe_text(data.get("dataset_error"), 1000),
            "pipeline_stage": pipeline_stage,
            "notify_email": notify_email,
            "notify_name": notify_name,
            "notification_status": notification_status,
            "notification_language": notification_language,
            "notification_error": _safe_text(data.get("notification_error"), 500),
        }
        return job

    def load_persisted(self) -> int:
        """Recharge les jobs persistés ; un job interrompu n'est jamais marqué terminé."""
        loaded = 0
        with self._lock:
            for entry in sorted(self.reports_dir.iterdir()):
                if not entry.is_dir():
                    continue
                job_file = entry / "job.json"
                if not job_file.is_file():
                    continue
                try:
                    data = json.loads(job_file.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    logger.warning("Job ignoré : fichier illisible dans %s.", entry.name)
                    continue
                if not isinstance(data, dict):
                    continue
                job = self._normalize_loaded(data, entry.name)
                if job is None or job["id"] in self._jobs:
                    continue
                if job["status"] in ACTIVE_STATUSES:
                    job["status"] = "error"
                    job["interrupted"] = True
                    job["finished_at"] = job.get("finished_at") or _now_iso()
                    job["progress"] = 100
                    job["error"] = (
                        "Traitement interrompu (arrêt du processus) : reprise nécessaire. "
                        "Les informations de reprise ne sont pas disponibles."
                    )
                    job["pipeline_stage"] = "interrupted"
                    if job.get("dataset_status") in ("pending", "queued", "running"):
                        job["dataset_status"] = "error"
                        job["dataset_error"] = "Pipeline datasets interrompu."
                    if job.get("notification_status") in ("pending", "sending"):
                        job["notification_status"] = "failed"
                        job["notification_error"] = (
                            "Notification non envoyée : traitement interrompu."
                        )
                    try:
                        self._persist(job)
                    except OSError:
                        logger.warning(
                            "Impossible de persister l'état interrompu de %s.", job["id"]
                        )
                if (
                    job.get("notify_email")
                    and job.get("notification_status") in ("pending", "sending")
                    and job["status"] in TERMINAL_STATUSES
                ):
                    job["notification_status"] = "failed"
                    job["notification_error"] = (
                        "Notification non envoyée : arrêt du processus avant l'envoi."
                    )
                self._jobs[job["id"]] = job
                loaded += 1
        return loaded

    # ------------------------------------------------------------------ lecture
    def get(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            job = self._jobs.get(job_id)
            return dict(job) if job is not None else None

    def list_jobs(self) -> list[dict[str, Any]]:
        with self._lock:
            jobs = [dict(job) for job in self._jobs.values()]
        return sorted(jobs, key=lambda item: item.get("created_at") or "", reverse=True)

    def review_file(self, job_id: str) -> Path | None:
        """Retourne le chemin résolu du fichier review_*.json, confiné au dossier du job."""
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return None
            try:
                job_dir = self._job_dir(job)
            except ValueError:
                return None
            slug = job.get("slug")
            if not isinstance(slug, str) or not _SAFE_SLUG.fullmatch(slug):
                return None
            candidate = job_dir / f"review_{slug}.json"
            try:
                resolved = candidate.resolve()
            except OSError:
                return None
            if not resolved.is_relative_to(job_dir) or not resolved.is_relative_to(
                self.reports_dir
            ):
                return None
            return resolved if resolved.is_file() else None

    def report_file(self, job_id: str, name: str) -> Path | None:
        """Retourne le chemin résolu d'un rapport autorisé, confiné au dossier du job."""
        if name not in REPORT_NAMES:
            return None
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return None
            try:
                job_dir = self._job_dir(job)
            except ValueError:
                return None
            reported = job.get("report_paths", {}).get(name)
            slug = job["slug"]
            candidates: list[Path] = [job_dir / f"{name}_{slug}.json"]
            if isinstance(reported, str) and reported.strip():
                path = Path(reported)
                candidates.append(path if path.is_absolute() else job_dir / path)
            for candidate in candidates:
                try:
                    resolved = candidate.resolve()
                except OSError:
                    continue
                if not resolved.is_relative_to(job_dir) or not resolved.is_relative_to(
                    self.reports_dir
                ):
                    continue
                if resolved.is_file():
                    return resolved
            return None

    # ------------------------------------------------------------------ cycle de vie
    def create(
        self,
        *,
        pr_url: str,
        slug: str,
        workspace_name: str | None,
        no_llm: bool,
        max_llm_calls: int | None,
        run_datasets: bool = False,
        notify_email: str | None = None,
        notify_name: str | None = None,
        language: str = "fr",
    ) -> dict[str, Any]:
        with self._lock:
            for existing in self._jobs.values():
                if existing.get("slug") == slug and existing.get("status") in ACTIVE_STATUSES:
                    raise JobConflictError(
                        "Une revue est déjà en cours pour cette Pull Request. "
                        "Attendez sa fin avant de relancer."
                    )
            # Une nouvelle revue du même slug remplace l'ancien job dans le dossier partagé.
            for old_id in [
                item_id for item_id, item in self._jobs.items() if item.get("slug") == slug
            ]:
                if self._jobs[old_id].get("status") in TERMINAL_STATUSES:
                    self._jobs.pop(old_id, None)
                    self._started.discard(old_id)
            job_id = f"{slug}-{uuid.uuid4().hex[:8]}"
            job = {
                "id": job_id,
                "status": "queued",
                "created_at": _now_iso(),
                "started_at": None,
                "finished_at": None,
                "pr_url": pr_url,
                "workspace_name": workspace_name,
                "no_llm": bool(no_llm),
                "max_llm_calls": max_llm_calls,
                "slug": slug,
                "error": None,
                "report_paths": {},
                "degraded_agents": [],
                "llm_calls": None,
                "progress": 0,
                "run_datasets": bool(run_datasets),
                "dataset_status": "pending" if run_datasets else "disabled",
                "dataset_tasks": [],
                "dataset_error": None,
                "pipeline_stage": "review",
                "notify_email": notify_email,
                "notify_name": _safe_text(notify_name, 100) or None,
                "notification_status": "pending" if notify_email else "disabled",
                "notification_language": normalize_language(language),
                "notification_error": None,
            }
            self._job_dir(job).mkdir(parents=True, exist_ok=True)
            self._jobs[job_id] = job
            self._persist(job)
            return dict(job)

    def update(self, job_id: str, **changes: Any) -> dict[str, Any] | None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return None
            job.update(changes)
            self._persist(job)
            return dict(job)

    def submit(
        self,
        *,
        pr_url: str,
        slug: str,
        workspace_name: str | None,
        no_llm: bool,
        max_llm_calls: int | None,
        runner,
        run_datasets: bool = False,
        dataset_runner=None,
        notify_email: str | None = None,
        notify_name: str | None = None,
        language: str = "fr",
    ) -> dict[str, Any]:
        job = self.create(
            pr_url=pr_url,
            slug=slug,
            workspace_name=workspace_name,
            no_llm=no_llm,
            max_llm_calls=max_llm_calls,
            run_datasets=run_datasets,
            notify_email=notify_email,
            notify_name=notify_name,
            language=language,
        )
        return self.start(job["id"], runner, dataset_runner)

    def start(self, job_id: str, runner, dataset_runner=None) -> dict[str, Any]:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                raise KeyError(job_id)
            if job_id in self._started or job.get("status") != "queued":
                return dict(job)
            self._started.add(job_id)
        thread = threading.Thread(
            target=self._execute,
            args=(job_id, runner, dataset_runner),
            name=f"review-job-{job_id}",
            daemon=True,
        )
        try:
            thread.start()
        except Exception:
            with self._lock:
                self._started.discard(job_id)
            raise
        return dict(job)

    def _execute(self, job_id: str, runner, dataset_runner=None) -> None:
        job = self.get(job_id)
        if job is None:
            return
        started_at = _now_iso()
        self.update(
            job_id,
            status="running",
            started_at=started_at,
            progress=5,
            pipeline_stage="review",
        )
        try:
            job_dir = self._job_dir(job)
            llm = None
            if job.get("no_llm"):
                from src.services.llm_service import OfflineLLM

                llm = OfflineLLM()
            call_kwargs = {
                "pr_url": job["pr_url"],
                "workspace_name": job.get("workspace_name"),
                "output_dir": str(job_dir),
                "llm": llm,
                "max_llm_calls": job.get("max_llm_calls"),
            }
            if hasattr(runner, "run") and not callable(runner):
                result = runner.run(**call_kwargs)
            else:
                result = runner(**call_kwargs)
            if not isinstance(result, dict):
                result = {}
            index = result.get("review_index")
            if not isinstance(index, dict):
                index = {}
            report_paths = result.get("report_paths")
            if not isinstance(report_paths, dict):
                report_paths = index.get("report_paths")
            if not isinstance(report_paths, dict):
                report_paths = {}
            safe_paths: dict[str, str] = {}
            for name in REPORT_NAMES:
                value = report_paths.get(name)
                if isinstance(value, str) and value:
                    safe_paths[name] = value
                else:
                    candidate = job_dir / f"{name}_{job['slug']}.json"
                    if candidate.is_file():
                        safe_paths[name] = str(candidate.resolve())
            degraded = result.get("degraded_agents")
            if not isinstance(degraded, list):
                degraded = index.get("degraded_agents")
            if not isinstance(degraded, list):
                degraded = []
            llm_calls = result.get("llm_calls")
            if llm_calls is None:
                llm_calls = index.get("llm_calls")
            requested_datasets = bool(job.get("run_datasets"))
            self.update(
                job_id,
                report_paths=safe_paths,
                degraded_agents=[str(item) for item in degraded],
                llm_calls=llm_calls,
                progress=55 if requested_datasets else 90,
                pipeline_stage="datasets" if requested_datasets else "complete",
            )
            if requested_datasets:
                self._run_dataset_stage(job_id, job, dataset_runner)
            self.update(
                job_id,
                status="done",
                finished_at=_now_iso(),
                progress=100,
                error=None,
            )
            self._notify(job_id)
        except Exception as exc:  # noqa: BLE001 - l'erreur est exposée de façon contrôlée
            logger.error("Job %s échoué (type=%s).", job_id, type(exc).__name__)
            requested_datasets = bool(job.get("run_datasets"))
            current = self.get(job_id) or {}
            if requested_datasets:
                dataset_status = current.get("dataset_status")
                if dataset_status in ("pending", "queued", "running"):
                    dataset_status = "skipped"
                elif dataset_status not in DATASET_STATUSES:
                    dataset_status = "skipped"
                dataset_error = current.get("dataset_error") or (
                    "Non exécuté : la revue a échoué."
                )
            else:
                dataset_status = "disabled"
                dataset_error = None
            self.update(
                job_id,
                status="error",
                finished_at=_now_iso(),
                progress=100,
                error=_safe_error(exc),
                dataset_status=dataset_status,
                dataset_error=dataset_error,
                pipeline_stage="review_error",
            )
            self._notify(job_id)

    def _notify(self, job_id: str) -> None:
        """Envoie au plus une notification email sans jamais faire échouer la revue."""
        try:
            notifier = getattr(self, "notifier", None)
            job = self.get(job_id)
            if not job or not job.get("notify_email"):
                return
            if job.get("status") not in TERMINAL_STATUSES:
                return
            if job.get("notification_status") != "pending":
                return
            with self._lock:
                current = self._jobs.get(job_id)
                if current is None or current.get("notification_status") != "pending":
                    return
                current["notification_status"] = "sending"
                current["notification_error"] = None
                try:
                    self._persist(current)
                except OSError:
                    logger.warning("Notification du job %s : persistance impossible.", job_id)
                snapshot = dict(current)
            language = normalize_language(snapshot.get("notification_language"))
            status = "sent"
            error_text: str | None = None
            try:
                if notifier is None:
                    raise RuntimeError("Service de notification non configuré.")
                from src.ui.presentation import build_review_presentation

                presentation = build_review_presentation(
                    self, snapshot, language, include_raw=False
                )
                send_kwargs: dict[str, Any] = {
                    "to": str(snapshot["notify_email"]),
                    "language": language,
                    "presentation": presentation,
                }
                if snapshot.get("notify_name") and _callable_accepts_kwarg(
                    notifier.send if hasattr(notifier, "send") and not callable(notifier) else notifier,  # noqa: E501
                    "recipient_name",
                ):
                    send_kwargs["recipient_name"] = str(snapshot["notify_name"])
                if hasattr(notifier, "send") and not callable(notifier):
                    notifier.send(**send_kwargs)
                else:
                    notifier(**send_kwargs)
            except Exception as exc:  # noqa: BLE001 - échec isolé de la notification
                status = "failed"
                error_text = _safe_text(str(exc), 500)
                logger.error(
                    "Notification email du job %s échouée (type=%s).",
                    job_id,
                    type(exc).__name__,
                )
            with self._lock:
                current = self._jobs.get(job_id)
                if current is not None:
                    current["notification_status"] = status
                    current["notification_error"] = error_text if status == "failed" else None
                    try:
                        self._persist(current)
                    except OSError:
                        logger.warning(
                            "Notification du job %s : état final non persisté.", job_id
                        )
        except Exception as exc:  # noqa: BLE001 - la revue ne doit jamais échouer ici
            logger.error(
                "Notification du job %s impossible (type=%s).", job_id, type(exc).__name__
            )

    def _run_dataset_stage(self, job_id: str, job: dict[str, Any], dataset_runner) -> None:
        if dataset_runner is None:
            self.update(
                job_id,
                dataset_status="skipped",
                dataset_error="Pipeline datasets non configuré ou désactivé.",
                pipeline_stage="complete",
            )
            return
        self.update(job_id, dataset_status="queued")

        def on_progress(event: Any) -> None:
            if not isinstance(event, dict):
                return
            changes: dict[str, Any] = {}
            candidate = event.get("dataset_status")
            if candidate in DATASET_STATUSES:
                changes["dataset_status"] = candidate
            if "tasks" in event:
                changes["dataset_tasks"] = _sanitize_dataset_tasks(event.get("tasks"))
            candidate_progress = event.get("progress")
            if (
                isinstance(candidate_progress, int)
                and not isinstance(candidate_progress, bool)
                and 0 <= candidate_progress <= 100
            ):
                changes["progress"] = candidate_progress
            if changes:
                self.update(job_id, **changes)

        try:
            if hasattr(dataset_runner, "run") and not callable(dataset_runner):
                result = dataset_runner.run(job=dict(job), progress=on_progress)
            else:
                result = dataset_runner(job=dict(job), progress=on_progress)
        except Exception as exc:  # noqa: BLE001 - la revue reste disponible
            logger.error(
                "Pipeline datasets du job %s échoué (type=%s).", job_id, type(exc).__name__
            )
            self.update(
                job_id,
                dataset_status="error",
                dataset_error=_safe_error(exc),
                pipeline_stage="complete",
            )
            return
        if not isinstance(result, dict):
            result = {}
        tasks = _sanitize_dataset_tasks(result.get("tasks"))
        status = result.get("status")
        if status not in ("done", "partial", "error", "skipped", "unavailable"):
            statuses = [item["status"] for item in tasks]
            if statuses and all(item == "done" for item in statuses):
                status = "done"
            elif any(item == "done" for item in statuses):
                status = "partial"
            elif statuses and all(item in {"unavailable", "skipped"} for item in statuses):
                status = "unavailable"
            else:
                status = "error"
        error = _safe_text(result.get("error"), 1000)
        self.update(
            job_id,
            dataset_tasks=tasks,
            dataset_status=status,
            dataset_error=error,
            pipeline_stage="complete",
        )
