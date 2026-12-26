"""Migration additive Phase B : schéma SQLite d'authentification, sans toucher aux rapports."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

try:
    import _bootstrap  # noqa: F401
except ImportError:
    pass

from src.ui.auth import database_summary, initialize_database

HISTORICAL_DIRS = ("algodelinux_cubic_1", "cmolloja01_python_scripts_1")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def snapshot_reports(reports_dir: Path, names: tuple[str, ...] = HISTORICAL_DIRS) -> dict[str, Any]:
    files: dict[str, str] = {}
    job_ids: dict[str, str] = {}
    for name in names:
        directory = (reports_dir / name).resolve()
        if not directory.is_dir():
            continue
        for path in sorted(item for item in directory.rglob("*") if item.is_file()):
            relative = path.relative_to(reports_dir.resolve()).as_posix()
            files[relative] = _sha256(path)
        job_file = directory / "job.json"
        if job_file.is_file():
            try:
                payload = json.loads(job_file.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                payload = {}
            if isinstance(payload, dict) and isinstance(payload.get("id"), str):
                job_ids[name] = payload["id"]
    return {"files": files, "job_ids": job_ids}


def _ensure_no_historical_ownership(db_path: Path, job_ids: dict[str, str]) -> dict[str, Any]:
    import sqlite3

    if not job_ids or not db_path.is_file():
        return {"historical_job_ids": job_ids, "ownership_rows_for_historical": 0}
    connection = sqlite3.connect(db_path, timeout=10)
    try:
        placeholders = ",".join("?" for _ in job_ids)
        rows = connection.execute(
            f"SELECT job_id FROM review_ownership WHERE job_id IN ({placeholders})",
            tuple(job_ids.values()),
        ).fetchall()
        return {
            "historical_job_ids": job_ids,
            "ownership_rows_for_historical": len(rows),
        }
    finally:
        connection.close()


def migrate(
    db_path: Path,
    reports_dir: Path,
    *,
    apply: bool = False,
    historical_names: tuple[str, ...] = HISTORICAL_DIRS,
) -> dict[str, Any]:
    before = snapshot_reports(reports_dir, historical_names)
    summary_before = database_summary(db_path)
    if apply:
        created = initialize_database(db_path)
    else:
        created = {
            "db_path": str(db_path.resolve()),
            "created": False,
            "schema_version": None,
            "tables": summary_before.get("tables", []),
        }
    after = snapshot_reports(reports_dir, historical_names)
    summary_after = database_summary(db_path) if apply else summary_before
    ownership_check = _ensure_no_historical_ownership(db_path, after["job_ids"])
    reports_unchanged = before["files"] == after["files"]
    return {
        "mode": "apply" if apply else "dry-run",
        "db_before": summary_before,
        "db_after": summary_after,
        "migration": created,
        "reports_checked": len(before["files"]),
        "reports_unchanged": reports_unchanged,
        "historical_ownership": ownership_check,
        "ok": bool(
            reports_unchanged
            and ownership_check["ownership_rows_for_historical"] == 0
            and (not apply or summary_after.get("integrity") == "ok")
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Initialise le schéma SQLite Phase B sans modifier les rapports historiques."
    )
    parser.add_argument("--db-path", default="data/codeguard.db")
    parser.add_argument("--reports-dir", default="reports")
    parser.add_argument("--apply", action="store_true", help="Écrit réellement le schéma SQLite")
    parser.add_argument(
        "--historical-dir",
        action="append",
        default=None,
        help="Dossier historique à vérifier (répétable ; défaut : les deux analyses historiques)",
    )
    args = parser.parse_args()
    names = tuple(args.historical_dir) if args.historical_dir else HISTORICAL_DIRS
    result = migrate(
        Path(args.db_path),
        Path(args.reports_dir),
        apply=bool(args.apply),
        historical_names=names,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if not result["ok"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
