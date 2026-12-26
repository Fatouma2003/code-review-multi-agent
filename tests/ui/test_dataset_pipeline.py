"""Tests du pipeline automatique agents → évaluations datasets."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from types import SimpleNamespace

from src.pipeline.dataset_suite import DatasetSuiteRunner
from src.ui import create_app

from tests.ui.auth_test_support import register_user

PR_URL = "https://github.com/demo/shop/pull/42"
SLUG = "demo_shop_42"
SECRET = "ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"


def _pipeline_settings(tmp_path: Path, **overrides):
    eval_root = tmp_path / "reports" / "eval"
    values = {
        "reports_dir": str(tmp_path / "reports"),
        "eval_dir": str(eval_root),
        "dataset_pipeline_enabled": True,
        "dataset_eval_dir": str(tmp_path / "workspaces" / "eval"),
        "dataset_pipeline_limit": 3,
        "dataset_pipeline_seed": 0,
        "dataset_pipeline_bootstrap": 10,
        "dataset_pipeline_timeout_seconds": 5,
        "dataset_pipeline_agents": "technical_debt,security",
        "dataset_pipeline_cls_ablations": True,
        "swebench_resolution_dir": str(eval_root / "swebench_resolution"),
        "swebench_harness_dir": str(eval_root / "swebench_resolution_harness"),
        "swebench_harness_report": "",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def _write_file(path: Path, content: str = "{}") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _prepare_pipeline_assets(root: Path) -> None:
    for name in ("msg", "cls", "ref"):
        _write_file(root / "workspaces" / "eval" / "codereviewer" / f"{name}_test_subset.jsonl", "{}\n")
    _write_file(root / "workspaces" / "eval" / "swebench" / "subset.json", "[]")
    (root / "workspaces" / "eval" / "swebench" / "repos").mkdir(parents=True, exist_ok=True)
    _write_file(root / "config" / "semgrep" / "local_rules.yaml", "rules: []\n")
    eval_root = root / "reports" / "eval"
    _write_file(eval_root / "swebench_resolution" / "predictions.jsonl", "{}\n")
    _write_file(eval_root / "swebench_resolution" / "results.json", "{}")
    _write_file(eval_root / "swebench_resolution_harness" / "harness" / "official.json", "{}")


def _job(job_id: str = "demo_shop_42-abcd1234", slug: str = SLUG) -> dict:
    return {"id": job_id, "slug": slug, "pr_url": PR_URL, "workspace_name": "demo-ws"}


def _fake_command_runner(calls: list, *, returncode: int = 0, stderr: str = ""):
    def runner(cmd, timeout):
        calls.append((cmd, timeout))
        out = Path(cmd[cmd.index("--output") + 1])
        out.mkdir(parents=True, exist_ok=True)
        (out / "results.json").write_text(
            json.dumps({"meta": {"generated_at": "2026-12-25T00:00:00+00:00"}}),
            encoding="utf-8",
        )
        return SimpleNamespace(returncode=returncode, stdout="ok", stderr=stderr)

    return runner


def test_suite_runs_five_tasks_in_order_with_distinct_reports(tmp_path):
    _prepare_pipeline_assets(tmp_path)
    calls: list = []
    events: list[dict] = []
    runner = DatasetSuiteRunner(
        _pipeline_settings(tmp_path),
        project_root=tmp_path,
        python_executable="python-test",
        command_runner=_fake_command_runner(calls),
    )
    result = runner.run(job=_job(), progress=events.append)

    assert result["status"] == "done"
    assert result["error"] is None
    assert [task["key"] for task in result["tasks"]] == [
        "msg",
        "cls",
        "ref",
        "swe_diagnosis",
        "swe_resolution",
    ]
    assert all(task["status"] == "done" for task in result["tasks"])
    assert all(task["duration_seconds"] is not None for task in result["tasks"])
    assert [task["task"] for task in result["tasks"]] == [
        "msg",
        "cls",
        "ref",
        "swebench",
        "swebench",
    ]
    ids = [task["report_id"] for task in result["tasks"]]
    assert len(set(ids)) == 5
    assert all(len(report_id) <= 80 for report_id in ids)
    assert ids[0] == "codereviewer_msg_demo_shop_42_abcd1234"
    assert ids[1].startswith("codereviewer_cls_")
    assert ids[2].startswith("codereviewer_ref_")
    assert ids[3].startswith("swebench_diag_")
    assert ids[4].startswith("swebench_static_")
    eval_root = (tmp_path / "reports" / "eval").resolve()
    for report_id in ids:
        assert (eval_root / report_id / "results.json").is_file()

    assert len(calls) == 5
    commands = {Path(cmd[1]).name: cmd for cmd, _timeout in calls}
    assert set(commands) == {
        "run_codereviewer_msg_eval.py",
        "run_codereviewer_cls_eval.py",
        "run_codereviewer_ref_eval.py",
        "run_swebench_diagnosis.py",
        "run_swebench_static_eval.py",
    }
    assert "--ablations" in commands["run_codereviewer_cls_eval.py"]
    ref_cmd = commands["run_codereviewer_ref_eval.py"]
    assert ref_cmd[ref_cmd.index("--mode") + 1] == "deterministic"
    assert "--llm-judge" not in commands["run_codereviewer_msg_eval.py"]
    static_cmd = commands["run_swebench_static_eval.py"]
    assert "--harness-report" in static_cmd
    assert static_cmd[static_cmd.index("--harness-report") + 1].endswith("official.json")
    assert "--generation-results" in static_cmd
    diag_cmd = commands["run_swebench_diagnosis.py"]
    assert "--security" in diag_cmd
    assert "--semgrep-config" in diag_cmd
    assert all(timeout == 5 for _cmd, timeout in calls)

    assert events[0]["dataset_status"] == "queued"
    assert any(event.get("dataset_status") == "running" for event in events)
    assert events[-1]["dataset_status"] == "done"
    log_root = tmp_path / "reports" / SLUG / "eval_logs"
    assert {path.name for path in log_root.glob("*.log")} == {
        "msg.log",
        "cls.log",
        "ref.log",
        "swe_diagnosis.log",
        "swe_resolution.log",
    }


def test_suite_marks_missing_inputs_unavailable_not_zero(tmp_path):
    msg = _write_file(
        tmp_path / "workspaces" / "eval" / "codereviewer" / "msg_test_subset.jsonl",
        "{}\n",
    )
    calls: list = []
    runner = DatasetSuiteRunner(
        _pipeline_settings(tmp_path),
        project_root=tmp_path,
        python_executable="python-test",
        command_runner=_fake_command_runner(calls),
    )
    result = runner.run(job=_job())

    assert result["status"] == "partial"
    assert len(calls) == 1
    assert Path(calls[0][0][calls[0][0].index("--data") + 1]) == msg
    statuses = {task["key"]: task["status"] for task in result["tasks"]}
    assert statuses["msg"] == "done"
    assert statuses["cls"] == statuses["ref"] == "unavailable"
    assert statuses["swe_diagnosis"] == statuses["swe_resolution"] == "unavailable"
    assert result["error"] and "introuvable" in result["error"]


def test_suite_all_missing_is_unavailable_without_command(tmp_path):
    calls: list = []
    runner = DatasetSuiteRunner(
        _pipeline_settings(tmp_path),
        project_root=tmp_path,
        python_executable="python-test",
        command_runner=_fake_command_runner(calls),
    )
    result = runner.run(job=_job())
    assert result["status"] == "unavailable"
    assert calls == []
    assert all(task["status"] == "unavailable" for task in result["tasks"])
    assert result["error"] and "introuvable" in result["error"]


def test_suite_command_failure_masks_secrets_in_tasks_and_logs(tmp_path):
    _prepare_pipeline_assets(tmp_path)
    calls: list = []
    runner = DatasetSuiteRunner(
        _pipeline_settings(tmp_path),
        project_root=tmp_path,
        python_executable="python-test",
        command_runner=_fake_command_runner(
            calls, returncode=2, stderr=f"échec {SECRET} token=supersecret123"
        ),
    )
    result = runner.run(job=_job())
    assert result["status"] == "error"
    assert all(task["status"] == "error" for task in result["tasks"])
    assert all("[REDACTED]" in task["reason"] for task in result["tasks"])
    assert SECRET not in json.dumps(result, ensure_ascii=False)
    assert "supersecret123" not in json.dumps(result, ensure_ascii=False)
    for log in (tmp_path / "reports" / SLUG / "eval_logs").glob("*.log"):
        text = log.read_text(encoding="utf-8")
        assert "[REDACTED]" in text
        assert SECRET not in text and "supersecret123" not in text


def test_suite_does_not_overwrite_existing_report_directory(tmp_path):
    _prepare_pipeline_assets(tmp_path)
    runner = DatasetSuiteRunner(
        _pipeline_settings(tmp_path, dataset_pipeline_limit=3),
        project_root=tmp_path,
        python_executable="python-test",
        command_runner=_fake_command_runner([]),
    )
    existing = tmp_path / "reports" / "eval" / "codereviewer_msg_demo_shop_42_abcd1234"
    existing.mkdir(parents=True)
    (existing / "results.json").write_text('{"protected": true}', encoding="utf-8")
    result = runner.run(job=_job())
    msg_task = next(task for task in result["tasks"] if task["key"] == "msg")
    assert msg_task["status"] == "error"
    assert "non écrasé" in msg_task["reason"]
    assert json.loads((existing / "results.json").read_text(encoding="utf-8")) == {
        "protected": True
    }


def test_suite_missing_official_harness_marks_resolution_note(tmp_path):
    _prepare_pipeline_assets(tmp_path)
    for path in (tmp_path / "reports" / "eval" / "swebench_resolution_harness").rglob("*.json"):
        path.unlink()
    calls: list = []
    runner = DatasetSuiteRunner(
        _pipeline_settings(tmp_path),
        project_root=tmp_path,
        python_executable="python-test",
        command_runner=_fake_command_runner(calls),
    )
    result = runner.run(job=_job())
    static_task = next(task for task in result["tasks"] if task["key"] == "swe_resolution")
    assert static_task["status"] == "done"
    assert "n'est pas confirmée" in static_task["note"]
    static_cmd = next(cmd for cmd, _t in calls if Path(cmd[1]).name == "run_swebench_static_eval.py")
    assert "--harness-report" not in static_cmd


def test_suite_serializes_concurrent_jobs_with_shared_lock(tmp_path):
    _prepare_pipeline_assets(tmp_path)
    lock = threading.Lock()
    calls: list = []
    first_started = threading.Event()
    release_first = threading.Event()
    guard = threading.Lock()
    active = 0
    max_active = 0

    def runner(cmd, timeout):
        nonlocal active, max_active
        with guard:
            active += 1
            max_active = max(max_active, active)
        calls.append(cmd)
        if not first_started.is_set():
            first_started.set()
            release_first.wait(timeout=5)
        try:
            out = Path(cmd[cmd.index("--output") + 1])
            out.mkdir(parents=True, exist_ok=True)
            (out / "results.json").write_text('{"meta": {}}', encoding="utf-8")
            return SimpleNamespace(returncode=0, stdout="ok", stderr="")
        finally:
            with guard:
                active -= 1

    suite = DatasetSuiteRunner(
        _pipeline_settings(tmp_path),
        project_root=tmp_path,
        python_executable="python-test",
        command_runner=runner,
        lock=lock,
    )
    results: dict[str, dict] = {}

    def run_job(job_id: str) -> None:
        results[job_id] = suite.run(job=_job(job_id=job_id))

    first = threading.Thread(target=run_job, args=("demo_shop_42-aaaaaaaa",))
    second = threading.Thread(target=run_job, args=("demo_shop_42-bbbbbbbb",))
    first.start()
    assert first_started.wait(timeout=2)
    second.start()
    time.sleep(0.2)
    assert len(calls) == 1
    assert max_active == 1
    release_first.set()
    first.join(timeout=10)
    second.join(timeout=10)
    assert not first.is_alive() and not second.is_alive()
    assert max_active == 1
    assert results["demo_shop_42-aaaaaaaa"]["status"] == "done"
    assert results["demo_shop_42-bbbbbbbb"]["status"] == "done"
    assert len(calls) == 10


# --------------------------------------------------------------------------- Flask


def _write_review_reports(output_dir: str) -> dict:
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
            "summary": "Synthèse valide.",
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


def _review_runner():
    calls: list = []

    def runner(**kwargs):
        calls.append(kwargs)
        paths = _write_review_reports(kwargs["output_dir"])
        return {"report_paths": paths, "degraded_agents": [], "llm_calls": 2}

    runner.calls = calls
    return runner


def _dataset_runner(eval_root: Path, *, block: bool = False, fail_message: str | None = None):
    calls: list = []
    started = threading.Event()
    release = threading.Event()
    if not block:
        release.set()

    def runner(*, job, progress):
        calls.append(job)
        token = job["id"].rsplit("-", 1)[-1]
        tasks = [
            {
                "key": "msg",
                "task": "msg",
                "label": "CodeReviewer MSG",
                "status": "running",
                "report_id": f"codereviewer_msg_{job['slug']}_{token}",
                "reason": None,
                "note": None,
                "duration_seconds": None,
            }
        ]
        progress({"dataset_status": "running", "progress": 70, "tasks": tasks})
        started.set()
        release.wait(timeout=5)
        if fail_message is not None:
            raise RuntimeError(fail_message)
        report_id = f"codereviewer_msg_{job['slug']}_{token}"
        folder = eval_root / report_id
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "results.json").write_text(
            json.dumps({"meta": {"generated_at": "2026-12-25T00:00:00+00:00"}}),
            encoding="utf-8",
        )
        done_tasks = [
            {
                **tasks[0],
                "status": "done",
                "duration_seconds": 1.25,
                "note": "Note dataset.",
            }
        ]
        progress({"dataset_status": "done", "progress": 95, "tasks": done_tasks})
        return {"status": "done", "tasks": done_tasks, "error": None}

    runner.calls = calls
    runner.started = started
    runner.release = release
    return runner


def _wait_job(registry, job_id: str, timeout: float = 5.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        job = registry.get(job_id)
        if job and job["status"] in ("done", "error"):
            return job
        time.sleep(0.02)
    raise AssertionError(f"job {job_id} non terminé")


def _submit(client, **data):
    payload = {
        "pr_url": PR_URL,
        "workspace_name": "",
        "max_llm_calls": "",
        "run_datasets": "1",
        **data,
    }
    return client.post("/reviews", data=payload)


def test_flask_chain_runs_datasets_after_review_and_links_report(tmp_path):
    settings = _pipeline_settings(tmp_path)
    review_runner = _review_runner()
    ds_runner = _dataset_runner(tmp_path / "reports" / "eval", block=True)
    app = create_app(
        settings=settings,
        runner=review_runner,
        dataset_runner=ds_runner,
    )
    client, user, _ = register_user(app)
    scoped = f"{SLUG}-u{user['id']}"
    index = client.get("/").get_data(as_text=True)
    assert 'name="run_datasets"' in index
    assert "Enchaîner automatiquement les évaluations datasets" in index
    response = _submit(client)
    assert response.status_code == 303
    job_id = response.headers["Location"].rstrip("/").split("/")[-1]
    registry = app.extensions["job_registry"]

    assert ds_runner.started.wait(timeout=2)
    running = registry.get(job_id)
    assert running is not None
    assert running["status"] == "running"
    assert running["pipeline_stage"] == "datasets"
    assert running["run_datasets"] is True
    assert running["dataset_status"] == "running"
    assert running["dataset_tasks"][0]["status"] == "running"
    assert set(running["report_paths"]) == {"dependency", "debt", "security", "synthesis"}
    persisted = json.loads((tmp_path / "reports" / scoped / "job.json").read_text(encoding="utf-8"))
    assert persisted["dataset_status"] == "running"
    assert persisted["run_datasets"] is True
    page_running = client.get(f"/reviews/{job_id}").get_data(as_text=True)
    assert "Évaluations datasets enchaînées" in page_running
    assert "CodeReviewer MSG" in page_running

    ds_runner.release.set()
    done = _wait_job(registry, job_id)
    assert done["status"] == "done"
    assert done["progress"] == 100
    assert done["dataset_status"] == "done"
    assert done["dataset_error"] is None
    assert done["pipeline_stage"] == "complete"
    report_id = f"codereviewer_msg_{scoped}_{job_id.rsplit('-', 1)[-1]}"
    # Le rapport est un lien vers le tableau de bord, pas une URL calculée dans le job.
    assert done["dataset_tasks"][0]["report_id"] == report_id
    page = client.get(f"/reviews/{job_id}").get_data(as_text=True)
    assert "Consulter" in page
    assert f"/benchmarks/msg/{report_id}" in page
    assert "indépendantes de la PR" in page
    download = client.get(f"/reviews/{job_id}/download/synthesis")
    assert download.status_code == 200


def test_flask_dataset_failure_keeps_review_available_and_masks_secret(tmp_path):
    settings = _pipeline_settings(tmp_path)
    ds_runner = _dataset_runner(
        tmp_path / "reports" / "eval", fail_message=f"panne {SECRET} token=supersecret123"
    )
    app = create_app(settings=settings, runner=_review_runner(), dataset_runner=ds_runner)
    client, user, _ = register_user(app)
    scoped = f"{SLUG}-u{user['id']}"
    response = _submit(client)
    job_id = response.headers["Location"].rstrip("/").split("/")[-1]
    job = _wait_job(app.extensions["job_registry"], job_id)
    assert job["status"] == "done"
    assert job["dataset_status"] == "error"
    assert job["dataset_error"] is not None
    assert "[REDACTED]" in job["dataset_error"]
    assert SECRET not in job["dataset_error"]
    assert "supersecret123" not in job["dataset_error"]
    assert client.get(f"/reviews/{job_id}/download/synthesis").status_code == 200
    page = client.get(f"/reviews/{job_id}").get_data(as_text=True)
    assert "Datasets :" in page
    assert SECRET not in page and "supersecret123" not in page
    persisted = (tmp_path / "reports" / scoped / "job.json").read_text(encoding="utf-8")
    assert SECRET not in persisted and "supersecret123" not in persisted


def test_flask_without_dataset_checkbox_skips_pipeline(tmp_path):
    settings = _pipeline_settings(tmp_path)
    ds_runner = _dataset_runner(tmp_path / "reports" / "eval")
    app = create_app(settings=settings, runner=_review_runner(), dataset_runner=ds_runner)
    client, _, _ = register_user(app)
    response = client.post(
        "/reviews",
        data={"pr_url": PR_URL, "workspace_name": "", "max_llm_calls": ""},
    )
    job_id = response.headers["Location"].rstrip("/").split("/")[-1]
    job = _wait_job(app.extensions["job_registry"], job_id)
    assert job["status"] == "done"
    assert job["run_datasets"] is False
    assert job["dataset_status"] == "disabled"
    assert ds_runner.calls == []
    page = client.get(f"/reviews/{job_id}").get_data(as_text=True)
    assert "non demandées pour cette revue" in page


def test_flask_dataset_request_without_runner_is_marked_skipped(tmp_path):
    settings = _pipeline_settings(tmp_path, dataset_pipeline_enabled=False)
    app = create_app(settings=settings, runner=_review_runner())
    client, _, _ = register_user(app)
    response = _submit(client)
    job_id = response.headers["Location"].rstrip("/").split("/")[-1]
    job = _wait_job(app.extensions["job_registry"], job_id)
    assert job["status"] == "done"
    assert job["dataset_status"] == "skipped"
    assert "non configuré" in job["dataset_error"]
    assert client.get(f"/reviews/{job_id}/download/synthesis").status_code == 200


def test_flask_dataset_task_payload_is_sanitized(tmp_path):
    settings = _pipeline_settings(tmp_path)
    def bad_runner(*, job, progress):
        tasks = [
            {
                "key": "x" * 80,
                "task": "../swebench",
                "label": "<script>alert(1)</script>",
                "status": "invented",
                "report_id": "../../job",
                "reason": "secret " + SECRET,
                "note": None,
                "duration_seconds": "bad",
            }
        ]
        progress({"dataset_status": "done", "tasks": tasks, "progress": 90})
        return {"status": "done", "tasks": tasks, "error": None}

    app = create_app(
        settings=settings,
        runner=_review_runner(),
        dataset_runner=bad_runner,
    )
    client, _, _ = register_user(app)
    response = _submit(client)
    job_id = response.headers["Location"].rstrip("/").split("/")[-1]
    job = _wait_job(app.extensions["job_registry"], job_id)
    task = job["dataset_tasks"][0]
    assert task["status"] == "error"
    assert task["task"] is None
    assert task["report_id"] is None
    assert task["duration_seconds"] is None
    assert SECRET not in task["reason"]
    assert len(task["key"]) == 48 and len(task["label"]) <= 120
    page = client.get(f"/reviews/{job_id}").get_data(as_text=True)
    assert "<script>alert(1)</script>" not in page
