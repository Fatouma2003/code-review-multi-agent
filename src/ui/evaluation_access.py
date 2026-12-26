"""Politique d'accès en lecture seule aux rapports d'évaluation persistés.

Les rapports officiels (sans propriétaire identifié) restent partagés entre utilisateurs
authentifiés. Les rapports personnalisés sont rattachés à un compte par le registre des jobs
et/ou par le suffixe utilisateur du rapport (`-u<id>_<jeton>`).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

_REPORT_ID = re.compile(r"^[a-z0-9][a-z0-9._-]{0,79}$")
_TASK_PREFIXES = (
    ("cls", ("codereviewer_cls",)),
    ("msg", ("codereviewer_msg",)),
    ("ref", ("codereviewer_ref",)),
    ("swebench", ("swebench_",)),
)
_OWNER_SUFFIX = re.compile(r"-u(\d+)_[0-9a-fA-F]{6,}$")
_WINDOWS_PATH = re.compile(r"(?<![^\s\"'(])[A-Za-z]:[\\/][^\s\"']+")
_POSIX_INTERNAL_PATH = re.compile(
    r"(?<![^\s\"'(])/(?:home|Users|mnt|var|tmp|app|opt|srv|etc)/[^\s\"']+"
)
_INTERNAL_RELATIVE = re.compile(r"reports[\\/](?:eval|[^\\/\s\"']+)[\\/][^\s\"']+")
_PREDICTIONS_REFERENCE = re.compile(r"[^\s\"']*predictions\.jsonl")
_SENSITIVE_KEYS = {
    "api_key",
    "apikey",
    "authorization",
    "access_token",
    "refresh_token",
    "session_token",
    "cookie",
    "password",
    "secret",
    "private_key",
}
_INTERNAL_PATH_KEYS = {
    "report_path",
    "predictions_path",
    "output_path",
    "workspace_path",
    "eval_root",
    "base_dir",
    "cwd",
    "how_to_evaluate",
}


def valid_report_id(report_id: Any) -> bool:
    return (
        isinstance(report_id, str)
        and bool(_REPORT_ID.fullmatch(report_id))
        and ".." not in report_id
        and any(
            report_id.startswith(prefix) for _, prefixes in _TASK_PREFIXES for prefix in prefixes
        )
    )


def report_owner_from_id(report_id: Any) -> int | None:
    """Extrait l'identifiant propriétaire quand le rapport est scopé utilisateur."""
    if not isinstance(report_id, str):
        return None
    match = _OWNER_SUFFIX.search(report_id)
    if match is None:
        return None
    try:
        owner = int(match.group(1))
    except ValueError:
        return None
    return owner if owner >= 1 else None


def ownership_from_jobs(
    jobs: list[dict[str, Any]] | None,
    ownership: dict[str, int] | None = None,
) -> dict[str, int]:
    """Associe les `report_id` déclarés par les jobs à l'utilisateur propriétaire du job."""
    owners: dict[str, int] = {}
    ownership = ownership or {}
    for job in jobs or []:
        if not isinstance(job, dict):
            continue
        job_id = str(job.get("id") or "")
        owner: int | None = None
        if job_id in ownership:
            try:
                owner = int(ownership[job_id])
            except (TypeError, ValueError):
                owner = None
        if owner is None:
            slug = str(job.get("slug") or "")
            match = re.search(r"-u(\d+)$", slug)
            if match:
                owner = int(match.group(1))
        if owner is None:
            continue
        for task in job.get("dataset_tasks") or []:
            if not isinstance(task, dict):
                continue
            report_id = task.get("report_id")
            if valid_report_id(report_id):
                owners[str(report_id)] = owner
        single = job.get("report_id")
        if valid_report_id(single):
            owners[str(single)] = owner
    return owners


def resolve_report_owner(
    report_id: str,
    *,
    report_owners: dict[str, int] | None = None,
) -> int | None:
    if report_owners and report_id in report_owners:
        return int(report_owners[report_id])
    return report_owner_from_id(report_id)


def report_scope(report_id: str, *, report_owners: dict[str, int] | None = None) -> str:
    owner = resolve_report_owner(report_id, report_owners=report_owners)
    return "personal" if owner else "official"


def is_report_allowed(
    report_id: str,
    user: dict[str, Any] | None,
    *,
    report_owners: dict[str, int] | None = None,
) -> bool:
    if not user:
        return False
    owner = resolve_report_owner(report_id, report_owners=report_owners)
    if owner is None:
        return True
    try:
        return int(user["id"]) == owner
    except (KeyError, TypeError, ValueError):
        return False


def _candidate_report_ids(eval_root: str | Path) -> list[str]:
    root = Path(eval_root)
    if not root.is_dir():
        return []
    try:
        entries = sorted(root.iterdir(), key=lambda item: item.name)
    except OSError:
        return []
    candidates: list[str] = []
    for entry in entries:
        if not valid_report_id(entry.name):
            continue
        try:
            if entry.is_dir():
                candidates.append(entry.name)
        except OSError:
            continue
    return candidates


def visible_report_ids(
    eval_root: str | Path,
    user: dict[str, Any] | None,
    *,
    jobs: list[dict[str, Any]] | None = None,
    ownership: dict[str, int] | None = None,
) -> set[str]:
    """Retourne les identifiants autorisés sans lire aucun fichier de résultats."""
    owners = ownership_from_jobs(jobs, ownership)
    return {
        report_id
        for report_id in _candidate_report_ids(eval_root)
        if is_report_allowed(report_id, user, report_owners=owners)
    }


def _scrub_string(value: str) -> str:
    if any(token in value for token in ("\x00",)):
        return value
    cleaned = _WINDOWS_PATH.sub("[internal path]", value)
    cleaned = _POSIX_INTERNAL_PATH.sub("[internal path]", cleaned)
    cleaned = _INTERNAL_RELATIVE.sub("[internal path]", cleaned)
    cleaned = _PREDICTIONS_REFERENCE.sub("[internal path]", cleaned)
    return cleaned


def _is_sensitive_key(key: str) -> bool:
    return key in _SENSITIVE_KEYS or key.endswith(("_secret", "_password", "_api_key"))


def sanitize_public_payload(value: Any) -> Any:
    """Supprime récursivement les chemins internes des réponses publiques."""
    if isinstance(value, dict):
        sanitized: dict[str, Any] = {}
        for key, item in value.items():
            key_text = str(key)
            lowered = key_text.lower()
            if lowered in _INTERNAL_PATH_KEYS or lowered.endswith("_path"):
                continue
            if _is_sensitive_key(lowered):
                continue
            sanitized[key] = sanitize_public_payload(item)
        return sanitized
    if isinstance(value, list):
        return [sanitize_public_payload(item) for item in value]
    if isinstance(value, tuple):
        return [sanitize_public_payload(item) for item in value]
    if isinstance(value, str):
        return _scrub_string(value)
    return value
