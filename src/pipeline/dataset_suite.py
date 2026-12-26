"""Enchaînement automatique des évaluations datasets après une revue de PR.

Les évaluations restent indépendantes du contenu de la PR : elles s'exécutent sur les
sous-ensembles locaux de référence et écrivent des rapports persistés dédiés au job.
Aucun résultat de dataset n'est attribué à la PR soumise.
"""

from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

from src.core.redaction import mask_secrets

logger = logging.getLogger(__name__)

_REPORT_ID = re.compile(r"^[a-z0-9][a-z0-9._-]{0,79}$")
_UNSAFE_FRAGMENT = re.compile(r"[^a-z0-9._-]")
_UNSAFE_TOKEN = re.compile(r"[^a-z0-9]")
_TASK_KINDS = {"cls", "msg", "ref", "swebench"}
_PROGRESS_BASE = 55
_PROGRESS_SPAN = 40

def _resolve_path(project_root: Path, value: str | Path) -> Path:
    path = Path(value)
    if not path.is_absolute():
        path = project_root / path
    return path.resolve()


def _safe_token(job_id: str) -> str:
    raw = str(job_id).rsplit("-", 1)[-1].lower()
    token = _UNSAFE_TOKEN.sub("", raw)[:8]
    return token or uuid.uuid4().hex[:8]


def _safe_slug(slug: str) -> str:
    cleaned = _UNSAFE_FRAGMENT.sub("", str(slug).lower()).strip("._-")
    cleaned = cleaned.replace("..", "-")
    return (cleaned[:36].rstrip("._-") or "pr")


def _report_id(prefix: str, job: dict[str, Any]) -> str:
    token = _safe_token(str(job.get("id") or "job"))
    slug = _safe_slug(str(job.get("slug") or "pr"))
    base = f"{prefix}_{slug}_{token}"
    if len(base) > 80:
        base = f"{prefix}_{slug[: max(1, 80 - len(prefix) - len(token) - 2)]}_{token}"
    if not _REPORT_ID.fullmatch(base) or ".." in base:
        base = f"{prefix}_{token}"
    if not _REPORT_ID.fullmatch(base):
        raise ValueError("Identifiant de rapport dataset invalide.")
    return base


def _tail(text: str, limit: int = 300) -> str:
    compact = " ".join(str(text or "").split())
    if len(compact) <= limit:
        return compact
    return compact[-limit:]


def _error_reason(result: Any) -> str:
    if isinstance(result, BaseException):
        raw = str(result)
    else:
        raw = getattr(result, "stderr", "") or getattr(result, "stdout", "") or ""
    raw = mask_secrets(str(raw)).strip()
    return _tail(raw) if raw else "commande en échec sans sortie exploitable"


class DatasetSuiteRunner:
    """Lance successivement les évaluations locales et retourne un statut par tâche."""

    def __init__(
        self,
        settings: Any,
        *,
        eval_dir: str | Path | None = None,
        project_root: str | Path | None = None,
        python_executable: str | Path | None = None,
        command_runner: Callable[[list[str], int], Any] | None = None,
        lock: threading.Lock | None = None,
    ) -> None:
        self.project_root = (
            Path(project_root).resolve()
            if project_root is not None
            else Path(__file__).resolve().parents[2]
        )
        reports = getattr(settings, "reports_dir", "reports") or "reports"
        self.reports_dir = _resolve_path(self.project_root, reports)
        configured_eval = eval_dir if eval_dir is not None else getattr(settings, "eval_dir", None)
        if configured_eval is None:
            configured_eval = self.reports_dir / "eval"
        self.eval_dir = _resolve_path(self.project_root, configured_eval)
        self.dataset_eval_dir = _resolve_path(
            self.project_root,
            getattr(settings, "dataset_eval_dir", "workspaces/eval") or "workspaces/eval",
        )
        self.python = str(python_executable or sys.executable)
        self.limit = max(1, int(getattr(settings, "dataset_pipeline_limit", 5)))
        self.seed = int(getattr(settings, "dataset_pipeline_seed", 0))
        self.bootstrap = max(0, int(getattr(settings, "dataset_pipeline_bootstrap", 300)))
        self.timeout = max(1, int(getattr(settings, "dataset_pipeline_timeout_seconds", 600)))
        self.agents = str(
            getattr(settings, "dataset_pipeline_agents", "technical_debt,security")
        )
        self.cls_ablations = bool(getattr(settings, "dataset_pipeline_cls_ablations", True))
        self.resolution_dir = _resolve_path(
            self.project_root,
            getattr(settings, "swebench_resolution_dir", "")
            or (self.eval_dir / "swebench_resolution"),
        )
        self.harness_dir = _resolve_path(
            self.project_root,
            getattr(settings, "swebench_harness_dir", "")
            or (self.eval_dir / "swebench_resolution_harness"),
        )
        self.harness_report_override = str(
            getattr(settings, "swebench_harness_report", "") or ""
        ).strip()
        semgrep = str(
            getattr(settings, "dataset_pipeline_semgrep_config", "")
            or "config/semgrep/local_rules.yaml"
        )
        self.semgrep_config = _resolve_path(self.project_root, semgrep)
        self._command_runner = command_runner or self._default_command_runner
        self._lock = lock or threading.Lock()

    # ------------------------------------------------------------------ commandes
    def _default_command_runner(self, cmd: list[str], timeout: int) -> Any:
        env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
        return subprocess.run(
            cmd,
            cwd=self.project_root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
            env=env,
        )

    def _script(self, name: str) -> str:
        return str(self.project_root / "scripts" / name)

    def _latest_harness_report(self) -> Path | None:
        if self.harness_report_override:
            candidate = _resolve_path(self.project_root, self.harness_report_override)
            if candidate.is_file():
                return candidate
        if not self.harness_dir.is_dir():
            return None
        search_root = self.harness_dir / "harness"
        if not search_root.is_dir():
            search_root = self.harness_dir
        candidates = [path for path in search_root.rglob("*.json") if path.is_file()]
        if not candidates:
            return None
        return max(candidates, key=lambda path: (path.stat().st_mtime, path.name))

    # ------------------------------------------------------------------ plan
    def _build_specs(self, job: dict[str, Any]) -> list[dict[str, Any]]:
        data_root = self.dataset_eval_dir
        codereviewer = data_root / "codereviewer"
        swebench = data_root / "swebench"
        repos_dir = swebench / "repos"
        subset = swebench / "subset.json"
        predictions = self.resolution_dir / "predictions.jsonl"
        generation_results = self.resolution_dir / "results.json"
        harness_report = self._latest_harness_report()

        def cv_args(kind: str, data: Path, output: Path) -> list[str]:
            script = {
                "msg": "run_codereviewer_msg_eval.py",
                "cls": "run_codereviewer_cls_eval.py",
            }[kind]
            args = [
                self.python,
                self._script(script),
                "--data",
                str(data),
                "--limit",
                str(self.limit),
                "--seed",
                str(self.seed),
                "--agents",
                self.agents,
                "--bootstrap",
                str(self.bootstrap),
                "--output",
                str(output),
            ]
            if kind == "cls" and self.cls_ablations:
                args.append("--ablations")
            return args

        msg_data = codereviewer / "msg_test_subset.jsonl"
        cls_data = codereviewer / "cls_test_subset.jsonl"
        ref_data = codereviewer / "ref_test_subset.jsonl"
        msg_id = _report_id("codereviewer_msg", job)
        cls_id = _report_id("codereviewer_cls", job)
        ref_id = _report_id("codereviewer_ref", job)
        diag_id = _report_id("swebench_diag", job)
        static_id = _report_id("swebench_static", job)

        specs: list[dict[str, Any]] = [
            {
                "key": "msg",
                "task": "msg",
                "label": "CodeReviewer MSG — commentaires de référence",
                "report_id": msg_id,
                "requires": [msg_data],
                "args": lambda out, data=msg_data: cv_args("msg", data, out),
                "note": None,
            },
            {
                "key": "cls",
                "task": "cls",
                "label": "CodeReviewer CLS — qualité du diff et ablations",
                "report_id": cls_id,
                "requires": [cls_data],
                "args": lambda out, data=cls_data: cv_args("cls", data, out),
                "note": None,
            },
            {
                "key": "ref",
                "task": "ref",
                "label": "CodeReviewer REF — raffinement déterministe",
                "report_id": ref_id,
                "requires": [ref_data],
                "args": lambda out, data=ref_data: [
                    self.python,
                    self._script("run_codereviewer_ref_eval.py"),
                    "--data",
                    str(data),
                    "--limit",
                    str(self.limit),
                    "--seed",
                    str(self.seed),
                    "--mode",
                    "deterministic",
                    "--output",
                    str(out),
                ],
                "note": (
                    "Mode déterministe : aucun appel LLM ; un raffinement valide "
                    "n'est pas une résolution de bug."
                ),
            },
            {
                "key": "swe_diagnosis",
                "task": "swebench",
                "label": "SWE-bench — diagnostic des agents",
                "report_id": diag_id,
                "requires": [subset],
                "args": lambda out: self._diagnosis_args(out, subset, repos_dir),
                "note": "Diagnostic seul : ne conclut pas à une résolution.",
            },
            {
                "key": "swe_resolution",
                "task": "swebench",
                "label": "SWE-bench — validation statique et résolution officielle persistée",
                "report_id": static_id,
                "requires": [subset, predictions],
                "args": lambda out: self._static_args(
                    out, subset, predictions, generation_results, repos_dir, harness_report
                ),
                "note": (
                    None
                    if harness_report is not None
                    else (
                        "Aucun rapport harness officiel trouvé : "
                        "la résolution officielle n'est pas confirmée."
                    )
                ),
            },
        ]
        for spec in specs:
            spec["out_dir"] = self._report_dir(spec["report_id"])
        return specs

    def _diagnosis_args(self, out: Path, subset: Path, repos_dir: Path) -> list[str]:
        args = [
            self.python,
            self._script("run_swebench_diagnosis.py"),
            "--dataset",
            str(subset),
            "--repos-dir",
            str(repos_dir),
            "--security",
            "--bootstrap",
            str(self.bootstrap),
            "--seed",
            str(self.seed),
            "--output",
            str(out),
        ]
        if self.semgrep_config.is_file():
            args.extend(["--semgrep-config", str(self.semgrep_config)])
        return args

    def _static_args(
        self,
        out: Path,
        subset: Path,
        predictions: Path,
        generation_results: Path,
        repos_dir: Path,
        harness_report: Path | None,
    ) -> list[str]:
        args = [
            self.python,
            self._script("run_swebench_static_eval.py"),
            "--dataset",
            str(subset),
            "--predictions",
            str(predictions),
            "--repos-dir",
            str(repos_dir),
            "--output",
            str(out),
        ]
        if generation_results.is_file():
            args.extend(["--generation-results", str(generation_results)])
        if harness_report is not None:
            args.extend(["--harness-report", str(harness_report)])
        return args

    def _report_dir(self, report_id: str) -> Path:
        root = self.eval_dir.resolve()
        target = (root / report_id).resolve()
        if target.parent != root or not _REPORT_ID.fullmatch(report_id):
            raise ValueError("Sortie dataset hors du dossier d'évaluation autorisé.")
        return target

    # ------------------------------------------------------------------ exécution
    def _emit(
        self, progress: Callable[[dict[str, Any]], None] | None, event: dict[str, Any]
    ) -> None:
        if progress is None:
            return
        try:
            progress(event)
        except Exception:  # noqa: BLE001 - la progression ne doit pas interrompre l'évaluation
            logger.warning("Callback de progression dataset en erreur.", exc_info=False)

    def _write_log(
        self,
        job: dict[str, Any],
        key: str,
        cmd: list[str],
        result: Any,
        *,
        timed_out: bool = False,
    ) -> None:
        try:
            slug = str(job.get("slug") or "pr")
            job_dir = (self.reports_dir / slug).resolve()
            if job_dir.parent != self.reports_dir.resolve():
                return
            log_dir = job_dir / "eval_logs"
            log_dir.mkdir(parents=True, exist_ok=True)
            content = (
                f"$ {' '.join(cmd)}\n"
                f"timeout={timed_out}\n"
                f"returncode={getattr(result, 'returncode', 'n/d')}\n"
                "--- stdout ---\n"
                f"{getattr(result, 'stdout', '') or ''}\n"
                "--- stderr ---\n"
                f"{getattr(result, 'stderr', '') or ''}\n"
            )
            target = log_dir / f"{key}.log"
            target.write_text(mask_secrets(content), encoding="utf-8")
        except OSError:
            logger.warning("Journal dataset non écrit pour %s.", key)

    def _result_dict(self, spec: dict[str, Any], status: str, **extra: Any) -> dict[str, Any]:
        payload = {
            "key": spec["key"],
            "task": spec["task"],
            "label": spec["label"],
            "report_id": spec["report_id"],
            "status": status,
            "reason": None,
            "note": spec.get("note"),
            "duration_seconds": None,
        }
        payload.update(extra)
        return payload

    def run(
        self,
        *,
        job: dict[str, Any],
        progress: Callable[[dict[str, Any]], None] | None = None,
    ) -> dict[str, Any]:
        specs = self._build_specs(job)
        tasks = [self._result_dict(spec, "pending") for spec in specs]
        self._emit(
            progress,
            {
                "dataset_status": "queued",
                "tasks": tasks,
                "progress": _PROGRESS_BASE,
            },
        )
        with self._lock:
            completed_count = 0
            for spec in specs:
                missing = [str(path) for path in spec["requires"] if not Path(path).is_file()]
                if missing:
                    task = self._result_dict(
                        spec,
                        "unavailable",
                        reason=f"Fichier requis introuvable : {', '.join(missing)}",
                    )
                    tasks = [
                        task if item["key"] == spec["key"] else item for item in tasks
                    ]
                    completed_count += 1
                    self._emit(
                        progress,
                        {
                            "dataset_status": "running",
                            "tasks": tasks,
                            "progress": self._progress(completed_count, len(specs)),
                        },
                    )
                    continue

                out_dir: Path = spec["out_dir"]
                if out_dir.exists():
                    task = self._result_dict(
                        spec,
                        "error",
                        reason=f"Rapport déjà existant, non écrasé : {spec['report_id']}",
                    )
                    tasks = [
                        task if item["key"] == spec["key"] else item for item in tasks
                    ]
                    completed_count += 1
                    self._emit(
                        progress,
                        {
                            "dataset_status": "running",
                            "tasks": tasks,
                            "progress": self._progress(completed_count, len(specs)),
                        },
                    )
                    continue

                running = self._result_dict(spec, "running")
                tasks = [
                    running if item["key"] == spec["key"] else item for item in tasks
                ]
                self._emit(
                    progress,
                    {
                        "dataset_status": "running",
                        "tasks": tasks,
                        "progress": self._progress(completed_count, len(specs)),
                    },
                )

                cmd = spec["args"](out_dir)
                started = time.perf_counter()
                timed_out = False
                result: Any
                try:
                    result = self._command_runner(cmd, self.timeout)
                    returncode = int(getattr(result, "returncode", 1))
                except subprocess.TimeoutExpired as exc:
                    timed_out = True
                    result = exc
                    returncode = 124
                except Exception as exc:  # noqa: BLE001 - erreur exposée sans secret
                    result = exc
                    returncode = 1
                duration = round(time.perf_counter() - started, 3)
                self._write_log(job, spec["key"], cmd, result, timed_out=timed_out)

                if timed_out:
                    task = self._result_dict(
                        spec,
                        "error",
                        reason=f"Délai dépassé ({self.timeout} s).",
                        duration_seconds=duration,
                    )
                elif returncode != 0:
                    reason = _error_reason(result)
                    task = self._result_dict(
                        spec,
                        "error",
                        reason=f"Code retour {returncode} : {reason}",
                        duration_seconds=duration,
                    )
                else:
                    results_file = out_dir / "results.json"
                    if not results_file.is_file():
                        task = self._result_dict(
                            spec,
                            "error",
                            reason="results.json absent après l'exécution du script.",
                            duration_seconds=duration,
                        )
                    else:
                        try:
                            payload = json.loads(results_file.read_text(encoding="utf-8"))
                        except (OSError, UnicodeError, ValueError):
                            task = self._result_dict(
                                spec,
                                "error",
                                reason="results.json illisible ou JSON invalide.",
                                duration_seconds=duration,
                            )
                        else:
                            if not isinstance(payload, dict):
                                task = self._result_dict(
                                    spec,
                                    "error",
                                    reason="results.json ne contient pas un objet JSON.",
                                    duration_seconds=duration,
                                )
                            else:
                                task = self._result_dict(
                                    spec, "done", duration_seconds=duration
                                )
                tasks = [task if item["key"] == spec["key"] else item for item in tasks]
                completed_count += 1
                self._emit(
                    progress,
                    {
                        "dataset_status": "running",
                        "tasks": tasks,
                        "progress": self._progress(completed_count, len(specs)),
                    },
                )

        overall = self._overall_status(tasks)
        problem_tasks = [
            f"{item['label']} : {item.get('reason') or item['status']}"
            for item in tasks
            if item["status"] != "done"
        ]
        error = mask_secrets(" ; ".join(problem_tasks))[:1000] if problem_tasks else None
        summary = {"status": overall, "tasks": tasks, "error": error}
        self._emit(
            progress,
            {
                "dataset_status": overall,
                "tasks": tasks,
                "progress": _PROGRESS_BASE + _PROGRESS_SPAN,
            },
        )
        return summary

    @staticmethod
    def _progress(completed: int, total: int) -> int:
        if total <= 0:
            return _PROGRESS_BASE + _PROGRESS_SPAN
        return _PROGRESS_BASE + int(_PROGRESS_SPAN * completed / total)

    @staticmethod
    def _overall_status(tasks: list[dict[str, Any]]) -> str:
        statuses = [item["status"] for item in tasks]
        if statuses and all(status == "done" for status in statuses):
            return "done"
        if any(status == "done" for status in statuses):
            return "partial"
        if statuses and all(status in {"unavailable", "skipped"} for status in statuses):
            return "unavailable"
        return "error"


def task_link_is_safe(task: Any, report_id: Any) -> bool:
    return (
        isinstance(task, str)
        and task in _TASK_KINDS
        and isinstance(report_id, str)
        and bool(_REPORT_ID.fullmatch(report_id))
        and ".." not in report_id
    )
