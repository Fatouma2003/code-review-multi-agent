"""Tests d'isolation, de lecture seule et de nettoyage des réponses d'évaluation."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from src.ui import create_app
from src.ui.evaluation_access import (
    is_report_allowed,
    ownership_from_jobs,
    report_owner_from_id,
    report_scope,
    sanitize_public_payload,
    valid_report_id,
    visible_report_ids,
)

from tests.ui.auth_test_support import register_user

SECRET_PATH_WINDOWS = r"C:\Users\ADMIN\secret\predictions.jsonl"
SECRET_PATH_OTHER = r"D:\M1_AI\M2_Master\AI_Agentic\private\run.log"
SECRET_VALUE = "fake-secret-value-for-tests"


def _app(tmp_path: Path):
    return create_app(
        settings=SimpleNamespace(reports_dir=str(tmp_path / "reports")),
        runner=lambda **_kwargs: {},
    )


def _write(eval_root: Path, report_id: str, payload: dict) -> None:
    folder = eval_root / report_id
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "results.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def _cls_payload(marker: str, generated_at: str, *, agent: str = "SecurityAgent") -> dict:
    return {
        "meta": {
            "benchmark": "CodeReviewer-CLS",
            "generated_at": generated_at,
            "agents_evaluated": [agent],
            "counts": {"samples_evaluated": 2},
        },
        "metrics": {
            "n_samples": 2,
            "confusion": {"tp": 1, "fp": 0, "fn": 1, "tn": 0},
            "accuracy": 0.5,
            "precision": 1.0,
            "recall": 0.5,
            "f1": 0.6667,
            "mcc": 0.0,
            "balanced_accuracy": None,
            "prevalence": 1.0,
            "flag_rate": 0.5,
        },
        "samples": [
            {
                "sample_id": marker,
                "label": "comment",
                "prediction": "comment",
                "workspace_path": SECRET_PATH_OTHER,
                "note": "voir reports/eval/secret/results.json",
            },
            {
                "sample_id": f"{marker}-2",
                "label": "no_comment",
                "prediction": "comment",
                "log": "reports/eval/secret/run.log",
            },
        ],
    }


def _msg_payload(marker: str, generated_at: str, agent: str) -> dict:
    return {
        "meta": {
            "benchmark": "CodeReviewer-MSG",
            "generated_at": generated_at,
            "agents_evaluated": [agent],
        },
        "comment_level": {
            "n_samples": 2,
            "n_reference_comments": 2,
            "n_predicted_findings": 2,
            "n_matched_pairs": 1,
            "n_matched_findings": 1,
            "n_addressable_references": 2,
            "n_addressable_matched_references": 1,
            "n_non_addressable_references": 0,
            "n_unmatched_findings": 1,
            "recall_all_references": 0.5,
            "recall_addressable_references": 0.5,
            "precision_lower_bound": 0.5,
            "overall": {"tp": 1, "fp": 1, "fn": 1, "recall": 0.5, "precision": 0.5, "f1": 0.5},
        },
        "comment_level_by_agent": {
            agent: {
                "n_findings": 2,
                "n_reference_comments": 2,
                "n_addressable_references": 2,
                "recall_all_references": 0.5,
                "recall_addressable_references": 0.5,
                "precision_lower_bound": 0.5,
                "tp": 1,
                "fp": 1,
                "fn": 1,
            }
        },
        "samples": [{"sample_id": marker, "label": "comment"}],
    }


def _static_payload(marker: str, generated_at: str) -> dict:
    return {
        "meta": {
            "benchmark": "SWE-bench-Static",
            "generated_at": generated_at,
            "model_name": "PatchGenerator",
            "harness": {
                "status": "not_evaluated",
                "note": f"journal {SECRET_PATH_OTHER}",
                "log_path": r"C:\Users\ADMIN\secret\harness.log",
            },
            "predictions_path": SECRET_PATH_WINDOWS,
            "api_key": SECRET_VALUE,
            "extra_secret": SECRET_VALUE,
        },
        "counts": {
            "instances_loaded": 2,
            "patches_generated": 1,
            "patches_empty": 1,
            "patches_applying_cleanly": 1,
            "patches_syntactically_valid": 1,
            "patches_same_files_as_reference": 1,
        },
        "rates": {
            "generation_rate": 0.5,
            "applies_cleanly_rate_among_generated": 1.0,
            "syntax_valid_rate_among_generated": 1.0,
            "same_files_rate_among_generated": 1.0,
        },
        "limitations": ["Harness non exécuté."],
        "instances": [
            {
                "instance_id": marker,
                "generation_status": "ok",
                "patch_generated": True,
                "applies_cleanly": True,
                "syntax_valid": True,
                "harness_validated": False,
                "resolution_status": "not_evaluated",
                "workspace_path": SECRET_PATH_OTHER,
                "log": "reports/eval/secret/run.log",
                "predictions": "predictions.jsonl",
            },
            {
                "instance_id": f"{marker}-2",
                "generation_status": "empty",
                "patch_generated": False,
                "applies_cleanly": False,
                "syntax_valid": False,
                "harness_validated": False,
                "resolution_status": "not_evaluated",
            },
        ],
    }


def _collect_reports(tmp_path: Path, ids: dict[str, str]):
    eval_root = tmp_path / "reports" / "eval"
    _write(
        eval_root,
        "codereviewer_cls",
        _cls_payload("official-cls", "2026-12-25T10:00:00+00:00", agent="OfficialAgent"),
    )
    _write(
        eval_root,
        "codereviewer_msg",
        _msg_payload("official-msg", "2026-12-25T10:01:00+00:00", "AgentOfficial"),
    )
    _write(
        eval_root,
        "swebench_static",
        _static_payload("official-instance", "2026-12-25T10:02:00+00:00"),
    )
    _write(
        eval_root,
        ids["a_cls"],
        _cls_payload("alice-secret-cls", "2026-12-25T11:00:00+00:00", agent="AgentAOwn"),
    )
    _write(
        eval_root,
        ids["b_cls"],
        _cls_payload("bob-secret-cls", "2026-12-25T12:00:00+00:00", agent="AgentBSecret"),
    )
    _write(
        eval_root,
        ids["a_msg"],
        _msg_payload("alice-secret-msg", "2026-12-25T11:01:00+00:00", "AgentAOwn"),
    )
    _write(
        eval_root,
        ids["b_msg"],
        _msg_payload("bob-secret-msg", "2026-12-25T12:01:00+00:00", "AgentBSecret"),
    )
    _write(
        eval_root,
        ids["a_static"],
        _static_payload("alice-secret-instance", "2026-12-25T11:02:00+00:00"),
    )
    _write(
        eval_root,
        ids["b_static"],
        _static_payload("bob-secret-instance", "2026-12-25T12:02:00+00:00"),
    )
    return eval_root


def _assert_clean(text: str, *, forbidden_ids: list[str], markers: list[str]) -> None:
    assert "predictions.jsonl" not in text
    assert "predictions_path" not in text
    assert SECRET_PATH_WINDOWS not in text
    assert SECRET_PATH_OTHER not in text
    assert "C:\\Users" not in text
    assert "D:\\M1_AI" not in text
    assert "reports/eval" not in text
    assert "api_key" not in text
    assert "extra_secret" not in text
    assert SECRET_VALUE not in text
    for forbidden in forbidden_ids:
        assert forbidden not in text
    for marker in markers:
        assert marker not in text


def test_access_helpers_validate_ids_suffixes_and_job_ownership(tmp_path):
    assert valid_report_id("codereviewer_cls_200")
    assert valid_report_id("codereviewer_msg_alice-u1_a1b2c3")
    assert valid_report_id("swebench_static")
    assert not valid_report_id("../codereviewer_cls")
    assert not valid_report_id("other_report")
    assert not valid_report_id("codereviewer_cls/evil")
    assert report_owner_from_id("codereviewer_cls_alice-u7_a1b2c3") == 7
    assert report_owner_from_id("codereviewer_cls_200") is None
    assert report_owner_from_id("codereviewer_cls_alice-u0_a1b2c3") is None
    assert report_scope("codereviewer_cls_alice-u7_a1b2c3") == "personal"
    assert report_scope("codereviewer_cls_200") == "official"

    jobs = [
        {
            "id": "job-1111111111111111",
            "slug": "pr-alice-u7",
            "dataset_tasks": [{"report_id": "codereviewer_cls_custom"}],
            "report_id": "swebench_static_custom",
        },
        {
            "id": "job-2222222222222222",
            "slug": "pr-other",
            "dataset_tasks": [{"report_id": "codereviewer_msg_custom"}],
        },
    ]
    owners = ownership_from_jobs(jobs, {"job-1111111111111111": 7})
    assert owners["codereviewer_cls_custom"] == 7
    assert owners["swebench_static_custom"] == 7
    assert "codereviewer_msg_custom" not in owners
    assert is_report_allowed("codereviewer_cls_custom", {"id": 7}, report_owners=owners)
    assert not is_report_allowed("codereviewer_cls_custom", {"id": 8}, report_owners=owners)
    assert is_report_allowed("official_report", {"id": 8}, report_owners=owners)
    assert not is_report_allowed("official_report", None, report_owners=owners)

    eval_root = tmp_path / "eval"
    _write(
        eval_root, "codereviewer_cls_a-u7_a1b2c3", _cls_payload("a", "2026-12-25T11:00:00+00:00")
    )
    _write(
        eval_root, "codereviewer_cls_b-u8_b1c2d3", _cls_payload("b", "2026-12-25T12:00:00+00:00")
    )
    _write(eval_root, "codereviewer_cls", _cls_payload("o", "2026-12-25T10:00:00+00:00"))
    assert visible_report_ids(eval_root, {"id": 7}) == {
        "codereviewer_cls_a-u7_a1b2c3",
        "codereviewer_cls",
    }
    assert visible_report_ids(eval_root, {"id": 8}) == {
        "codereviewer_cls_b-u8_b1c2d3",
        "codereviewer_cls",
    }


def test_sanitizer_removes_internal_paths_predictions_and_secret_keys():
    payload = {
        "report_path": r"C:\Users\ADMIN\secret\results.json",
        "predictions_path": SECRET_PATH_WINDOWS,
        "api_key": SECRET_VALUE,
        "nested_secret": SECRET_VALUE,
        "note": f"fichier {SECRET_PATH_OTHER} et predictions.jsonl",
        "relative": "reports/eval/codereviewer_cls/results.json",
        "safe": 0.94,
    }
    clean = sanitize_public_payload(payload)
    assert "report_path" not in clean
    assert "predictions_path" not in clean
    assert "api_key" not in clean
    assert "nested_secret" not in clean
    assert clean["note"] == "fichier [internal path] et [internal path]"
    assert clean["relative"] == "[internal path]"
    assert clean["safe"] == 0.94


def test_two_users_isolated_on_api_and_official_reports_read_only(tmp_path):
    app = _app(tmp_path)
    client_a, user_a, _ = register_user(app, email="alice@example.com", name="Alice")
    client_b, user_b, _ = register_user(app, email="bob@example.com", name="Bob")
    assert user_a["id"] != user_b["id"]
    ids = {
        "a_cls": f"codereviewer_cls_alice-u{user_a['id']}_a1b2c3",
        "b_cls": f"codereviewer_cls_bob-u{user_b['id']}_b1c2d3",
        "a_msg": f"codereviewer_msg_alice-u{user_a['id']}_a1b2c3",
        "b_msg": f"codereviewer_msg_bob-u{user_b['id']}_b1c2d3",
        "a_static": f"swebench_static_alice-u{user_a['id']}_a1b2c3",
        "b_static": f"swebench_static_bob-u{user_b['id']}_b1c2d3",
    }
    _collect_reports(tmp_path, ids)

    for client, _own, other in (
        (client_a, user_a, ids["b_cls"]),
        (client_b, user_b, ids["a_cls"]),
    ):
        response = client.get("/api/benchmarks")
        assert response.status_code == 200
        body = response.get_data(as_text=True)
        payload = response.json
        assert payload["has_data"] is True
        assert payload["global_stats"]["categories_total"] == 6
        assert payload["status_taxonomy"] == [
            "measured_zero",
            "measured",
            "not_applicable",
            "insufficient_data",
            "not_evaluated",
            "in_progress",
            "failed",
            "available",
        ]
        assert other not in body
        assert "bob-secret" not in body
        assert "alice-secret" not in body
        _assert_clean(body, forbidden_ids=[other], markers=[])

    list_a = client_a.get("/api/benchmarks").json
    ids_a = {card["report_id"] for card in list_a["cards"]}
    assert "codereviewer_cls" in ids_a
    assert ids["a_cls"] in ids_a
    assert ids["b_cls"] not in ids_a
    assert ids["a_static"] in ids_a
    assert ids["b_static"] not in ids_a
    scope_by_id = {card["report_id"]: card["scope"] for card in list_a["cards"]}
    assert scope_by_id["codereviewer_cls"] == "official"
    assert scope_by_id[ids["a_cls"]] == "personal"

    list_b = client_b.get("/api/benchmarks").json
    ids_b = {card["report_id"] for card in list_b["cards"]}
    assert ids["b_cls"] in ids_b
    assert ids["a_cls"] not in ids_b
    assert "codereviewer_cls" in ids_b

    for (
        client,
        own_user,
        own_cls,
        _own_msg,
        own_static,
        other_cls,
        other_msg,
        other_static,
        other_marker,
    ) in (
        (
            client_a,
            user_a,
            ids["a_cls"],
            ids["a_msg"],
            ids["a_static"],
            ids["b_cls"],
            ids["b_msg"],
            ids["b_static"],
            "bob-secret",
        ),
        (
            client_b,
            user_b,
            ids["b_cls"],
            ids["b_msg"],
            ids["b_static"],
            ids["a_cls"],
            ids["a_msg"],
            ids["a_static"],
            "alice-secret",
        ),
    ):
        own_detail = client.get(f"/api/benchmarks/cls/{own_cls}")
        assert own_detail.status_code == 200
        assert own_detail.json["selected_report"] == own_cls
        if client is client_a:
            assert own_user["id"] == user_a["id"]
        else:
            assert own_user["id"] == user_b["id"]

        own_instance = client.get(f"/api/benchmarks/cls/{own_cls}/instance/0")
        assert own_instance.status_code == 200
        assert own_instance.json["sample_id"].startswith(
            "alice-secret-cls" if client is client_a else "bob-secret-cls"
        )
        _assert_clean(own_instance.get_data(as_text=True), forbidden_ids=[other_cls], markers=[])

        for url in (
            f"/api/benchmarks/cls/{other_cls}",
            f"/api/benchmarks/cls/{other_cls}/instance/0",
            f"/api/benchmarks/msg/{other_msg}",
            f"/api/benchmarks/msg/{other_msg}/instance/0",
            f"/api/benchmarks/swebench/{other_static}",
            f"/api/benchmarks/swebench/{other_static}/instance/0",
        ):
            denied = client.get(url)
            assert denied.status_code == 404, url
            denied_body = denied.get_data(as_text=True)
            assert other_cls not in denied_body
            assert other_msg not in denied_body
            assert other_static not in denied_body
            assert other_marker not in denied_body
            assert "results.json" not in denied_body
            _assert_clean(
                denied_body,
                forbidden_ids=[other_cls, other_msg, other_static],
                markers=[other_marker],
            )

        compare_denied = client.get(f"/api/benchmarks/compare/cls/{own_cls}/{other_cls}")
        assert compare_denied.status_code == 404
        assert other_cls not in compare_denied.get_data(as_text=True)

        compare_allowed = client.get(f"/api/benchmarks/compare/cls/{own_cls}/codereviewer_cls")
        assert compare_allowed.status_code == 200
        comparison = compare_allowed.json
        assert comparison["compatible"] is True
        assert comparison["left"]["report_id"] == own_cls
        assert comparison["right"]["report_id"] == "codereviewer_cls"
        _assert_clean(compare_allowed.get_data(as_text=True), forbidden_ids=[other_cls], markers=[])

        official = client.get("/api/benchmarks/cls/codereviewer_cls")
        assert official.status_code == 200
        official_payload = official.json
        assert official_payload["selected_report"] == "codereviewer_cls"
        assert official_payload["presentation"]["report"]["scope"] == "official"
        assert "official-cls" in official.get_data(as_text=True)

        official_instance = client.get("/api/benchmarks/cls/codereviewer_cls/instance/0")
        assert official_instance.status_code == 200
        assert official_instance.json["sample_id"] == "official-cls"

        official_static = client.get("/api/benchmarks/swebench/swebench_static")
        assert official_static.status_code == 200
        static_body = official_static.get_data(as_text=True)
        assert "official-instance" in static_body
        assert "alice-secret-instance" not in static_body
        assert "bob-secret-instance" not in static_body
        _assert_clean(static_body, forbidden_ids=[other_static], markers=[other_marker])

        own_static_detail = client.get(f"/api/benchmarks/swebench/{own_static}")
        assert own_static_detail.status_code == 200
        assert (
            "alice-secret-instance" if client is client_a else "bob-secret-instance"
        ) in own_static_detail.get_data(as_text=True)
        _assert_clean(
            own_static_detail.get_data(as_text=True), forbidden_ids=[other_static], markers=[]
        )

        list_task = client.get("/api/benchmarks/cls")
        assert list_task.status_code == 200
        task_reports = {item["report_id"] for item in list_task.json["reports"]}
        assert own_cls in task_reports
        assert other_cls not in task_reports
        assert "codereviewer_cls" in task_reports

        list_swe = client.get("/api/benchmarks/swebench")
        assert list_swe.status_code == 200
        reports_swe = {item["report_id"] for item in list_swe.json["reports"]}
        assert own_static in reports_swe
        assert other_static not in reports_swe
        assert "swebench_static" in reports_swe

    # Les rapports officiels restent en lecture seule et partagés entre utilisateurs authentifiés.
    for client in (client_a, client_b):
        response = client.get("/api/benchmarks/swebench/swebench_static")
        assert response.status_code == 200
        assert response.json["selected_report"] == "swebench_static"
        assert response.json["presentation"]["report"]["scope"] == "official"
    for method in ("post", "put", "patch", "delete"):
        response = getattr(client_a, method)("/api/benchmarks/cls/codereviewer_cls")
        assert response.status_code == 405


def test_legacy_routes_and_unauthenticated_requests_are_isolated(tmp_path):
    app = _app(tmp_path)
    client_a, user_a, _ = register_user(app, email="alice@example.com", name="Alice")
    client_b, user_b, _ = register_user(app, email="bob@example.com", name="Bob")
    ids = {
        "a_cls": f"codereviewer_cls_alice-u{user_a['id']}_a1b2c3",
        "b_cls": f"codereviewer_cls_bob-u{user_b['id']}_b1c2d3",
        "a_msg": f"codereviewer_msg_alice-u{user_a['id']}_a1b2c3",
        "b_msg": f"codereviewer_msg_bob-u{user_b['id']}_b1c2d3",
        "a_static": f"swebench_static_alice-u{user_a['id']}_a1b2c3",
        "b_static": f"swebench_static_bob-u{user_b['id']}_b1c2d3",
    }
    _collect_reports(tmp_path, ids)

    anonymous = app.test_client()
    for url in (
        "/api/benchmarks",
        "/api/benchmarks/cls/codereviewer_cls",
        "/api/benchmarks/swebench/swebench_static",
        "/benchmarks",
        "/benchmarks/agents",
        "/benchmarks/history",
        "/benchmarks/cls/codereviewer_cls",
        "/benchmarks/cls/codereviewer_cls/instance/0",
    ):
        response = anonymous.get(url)
        assert response.status_code == 401, url
        body = response.get_data(as_text=True)
        assert "official-cls" not in body
        assert "predictions.jsonl" not in body

    synthesis = client_a.get("/benchmarks")
    assert synthesis.status_code == 200
    synthesis_body = synthesis.get_data(as_text=True)
    assert ids["a_cls"] in synthesis_body
    assert "codereviewer_cls" in synthesis_body
    assert ids["b_cls"] not in synthesis_body
    assert "bob-secret" not in synthesis_body
    _assert_clean(
        synthesis_body, forbidden_ids=[ids["b_cls"], ids["b_msg"], ids["b_static"]], markers=[]
    )

    history_a = client_a.get("/benchmarks/history")
    assert history_a.status_code == 200
    history_a_body = history_a.get_data(as_text=True)
    assert ids["a_cls"] in history_a_body
    assert ids["b_cls"] not in history_a_body
    assert "codereviewer_cls" in history_a_body
    _assert_clean(
        history_a_body, forbidden_ids=[ids["b_cls"], ids["b_msg"], ids["b_static"]], markers=[]
    )

    history_b = client_b.get("/benchmarks/history")
    history_b_body = history_b.get_data(as_text=True)
    assert ids["b_cls"] in history_b_body
    assert ids["a_cls"] not in history_b_body

    agents_a = client_a.get("/benchmarks/agents")
    assert agents_a.status_code == 200
    agents_a_body = agents_a.get_data(as_text=True)
    assert "AgentAOwn" in agents_a_body
    assert "AgentOfficial" in agents_a_body
    assert "AgentBSecret" not in agents_a_body
    assert ids["b_msg"] not in agents_a_body
    assert "bob-secret" not in agents_a_body
    _assert_clean(agents_a_body, forbidden_ids=[ids["b_msg"]], markers=[])

    agents_b = client_b.get("/benchmarks/agents")
    agents_b_body = agents_b.get_data(as_text=True)
    assert "AgentBSecret" in agents_b_body
    assert "AgentOfficial" in agents_b_body
    assert "AgentAOwn" not in agents_b_body
    assert ids["a_msg"] not in agents_b_body
    assert "alice-secret" not in agents_b_body

    task_a = client_a.get("/benchmarks/cls")
    assert task_a.status_code == 200
    task_a_body = task_a.get_data(as_text=True)
    assert ids["a_cls"] in task_a_body
    assert ids["b_cls"] not in task_a_body
    assert "alice-secret-cls" in task_a_body
    assert "bob-secret-cls" not in task_a_body

    own_report = client_a.get(f"/benchmarks/cls/{ids['a_cls']}")
    assert own_report.status_code == 200
    own_body = own_report.get_data(as_text=True)
    assert "alice-secret-cls" in own_body
    _assert_clean(own_body, forbidden_ids=[ids["b_cls"], ids["b_msg"], ids["b_static"]], markers=[])

    for url in (
        f"/benchmarks/cls/{ids['b_cls']}",
        f"/benchmarks/cls/{ids['b_cls']}/instance/0",
        f"/benchmarks/msg/{ids['b_msg']}",
        f"/benchmarks/swebench/{ids['b_static']}",
        f"/benchmarks/swebench/{ids['b_static']}/instance/0",
    ):
        denied = client_a.get(url)
        assert denied.status_code == 404, url
        denied_body = denied.get_data(as_text=True)
        assert ids["b_cls"] not in denied_body
        assert ids["b_msg"] not in denied_body
        assert ids["b_static"] not in denied_body
        assert "bob-secret" not in denied_body
        assert "results.json" not in denied_body
        _assert_clean(
            denied_body,
            forbidden_ids=[ids["b_cls"], ids["b_msg"], ids["b_static"]],
            markers=["bob-secret"],
        )

    own_instance = client_a.get(f"/benchmarks/cls/{ids['a_cls']}/instance/0")
    assert own_instance.status_code == 200
    own_instance_body = own_instance.get_data(as_text=True)
    assert "alice-secret-cls" in own_instance_body
    _assert_clean(own_instance_body, forbidden_ids=[ids["b_cls"]], markers=[])

    official_report = client_a.get("/benchmarks/cls/codereviewer_cls")
    assert official_report.status_code == 200
    assert "official-cls" in official_report.get_data(as_text=True)
    official_instance = client_a.get("/benchmarks/cls/codereviewer_cls/instance/0")
    assert official_instance.status_code == 200
    assert "official-cls" in official_instance.get_data(as_text=True)

    static_official = client_a.get("/benchmarks/swebench/swebench_static")
    assert static_official.status_code == 200
    static_body = static_official.get_data(as_text=True)
    assert "official-instance" in static_body
    assert "alice-secret-instance" not in static_body
    assert "bob-secret-instance" not in static_body
    _assert_clean(
        static_body,
        forbidden_ids=[ids["b_static"]],
        markers=["bob-secret", "alice-secret-instance"],
    )
