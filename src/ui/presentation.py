"""Couche de présentation en lecture seule entre les rapports persistés et l'API.

Ce module ne recalcule aucune métrique et ne modifie aucun rapport original. Il adapte
les schémas réels (y compris les rapports imbriqués sous ``result``) vers un DTO localisé,
en distinguant les constats actifs, corrigés, préexistants et non classés.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from src.core.redaction import mask_finding_payload, mask_secrets
from src.services.github_service import GitHubService
from src.ui.jobs import REPORT_NAMES, JobRegistry
from src.ui.messages import _TEXTS, normalize_language, tr
from src.ui.notifications import mask_email

REPORT_ORDER = ("security", "debt", "dependency", "synthesis")
PRESENTATION_REPORT_ORDER = ("global", "security", "debt", "dependency", "synthesis")
DERIVED_REPORTS = ("global",)
REPORT_AGENT = {
    "security": "security",
    "debt": "technical_debt",
    "dependency": "dependency",
    "synthesis": "synthesizer",
}
REPORT_DOMAIN = {
    "security": "security",
    "debt": "quality",
    "dependency": "dependencies",
    "synthesis": "synthesis",
}
REPORT_TITLE_KEY = {
    "security": "security",
    "debt": "quality",
    "dependency": "dependencies",
    "synthesis": "synthesis",
}
CATEGORY_REPORTS = (
    ("security", "security"),
    ("quality", "debt"),
    ("dependencies", "dependency"),
)
SUPPORTED_AGENTS = ("dependency", "security", "technical_debt", "synthesizer", "unknown")
SUPPORTED_DOMAINS = ("security", "quality", "dependencies", "synthesis", "unknown")

_SEVERITY_ORDER = {"critical": 0, "important": 1, "remark": 2, "unknown": 3}
_SEVERITY_KEYS = ("critical", "important", "remark", "unknown")
_DOMAIN_KEYS = ("security", "quality", "dependencies", "synthesis", "unknown")
_AGENT_KEYS = ("security", "technical_debt", "dependency", "synthesizer", "unknown")
_SCOPE_ORDER = {"active": 0, "fixed": 1, "existing": 2, "unknown": 3}
_REPORT_SORT = {key: index for index, key in enumerate(REPORT_ORDER)}


def _clean(value: Any) -> Any:
    if isinstance(value, str):
        return mask_secrets(value)
    if isinstance(value, list):
        return [_clean(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _clean(item) for key, item in value.items()}
    return value


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return mask_secrets(value).strip()
    if isinstance(value, list):
        return "\n".join(text for text in (_text(item) for item in value) if text)
    if isinstance(value, dict):
        return json.dumps(_clean(value), ensure_ascii=False, sort_keys=True)
    return mask_secrets(str(value)).strip()


def _positive_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value > 0 else None
    if isinstance(value, str) and value.strip().isdigit():
        number = int(value.strip())
        return number if number > 0 else None
    return None


def _texts(lang: str) -> dict[str, str]:
    return _TEXTS[normalize_language(lang)]


def _category_label(lang: str, category: str) -> str:
    if not category:
        return tr(lang, "cat.unknown")
    key = f"cat.{category}"
    if key in _texts(lang):
        return tr(lang, key)
    return category


def _map_severity(value: Any) -> str:
    key = _text(value).lower()
    if not key:
        return "unknown"
    if key in ("critical", "blocker", "severe", "high"):
        return "critical"
    if key in ("medium", "moderate", "important"):
        return "important"
    if key in ("low", "info", "informational", "minor", "remark"):
        return "remark"
    return "unknown"


def _map_scope(value: Any) -> tuple[str, str]:
    key = _text(value).lower()
    if key in ("new", "modified"):
        return "active", key
    if key == "fixed":
        return "fixed", "fixed"
    if key == "existing":
        return "existing", "existing"
    return "unknown", "unknown"


def _agent_key_from_raw(raw: Any) -> str:
    text = _text(raw).lower()
    if not text:
        return "unknown"
    if "security" in text or "sécurit" in text or "securit" in text:
        return "security"
    if "debt" in text or "quality" in text or "qualit" in text or "dette" in text:
        return "technical_debt"
    if "dependency" in text or "depend" in text or "dépend" in text:
        return "dependency"
    if "synth" in text:
        return "synthesizer"
    return "unknown"


def _domain_from_agents(agents: Any) -> str:
    values = agents if isinstance(agents, list) else [agents]
    for value in values:
        key = _agent_key_from_raw(value)
        if key == "security":
            return "security"
        if key == "technical_debt":
            return "quality"
        if key == "dependency":
            return "dependencies"
    return "synthesis"


def _unwrap_report(report_key: str, raw: dict[str, Any]) -> dict[str, Any]:
    inner = raw.get("result")
    if isinstance(inner, dict):
        return inner
    return raw


def _raw_findings(report_key: str, raw: dict[str, Any]) -> list[dict[str, Any]]:
    inner = _unwrap_report(report_key, raw)
    candidates: list[Any]
    if report_key == "synthesis":
        candidates = [inner.get("correlated_findings"), inner.get("findings")]
    else:
        candidates = [inner.get("findings")]
    candidates.append(raw.get("findings"))
    for value in candidates:
        if isinstance(value, list):
            return [item for item in value if isinstance(item, dict)]
    return []


def _source_summary(report_key: str, raw: dict[str, Any]) -> str:
    inner = _unwrap_report(report_key, raw)
    for container in (inner, raw):
        for key in ("summary", "executive_summary"):
            value = container.get(key)
            if value:
                return _text(value)
    return ""


def _project_info(job: dict[str, Any]) -> dict[str, Any]:
    pr_url = _text(job.get("pr_url"))
    owner = repository = None
    number: int | None = None
    try:
        owner, repository, number = GitHubService.parse_pr_url(pr_url)
    except Exception:  # noqa: BLE001 - URL déjà validée à la soumission
        pass
    slug = _text(job.get("slug"))
    if owner and repository:
        name = f"{owner}/{repository}"
    else:
        name = slug.rsplit("-", 1)[0] if slug else ""
        if not name:
            name = _text(job.get("workspace_name")) or "Projet"
    return {
        "name": name,
        "owner": owner or "",
        "repository": repository or name,
        "pr_number": number,
        "pr_url": pr_url,
        "slug": slug,
    }


def _issue_id(report_key: str, finding: dict[str, Any], key_material: str) -> str:
    raw_id = _text(finding.get("id"))
    if raw_id:
        return raw_id
    finding_ids = finding.get("finding_ids")
    if isinstance(finding_ids, list):
        for item in finding_ids:
            text = _text(item)
            if text:
                return text
    digest = hashlib.sha1(f"{report_key}|{key_material}".encode()).hexdigest()[:10]
    return f"FIND-{digest}"


def _agent_info(report_key: str, finding: dict[str, Any], lang: str) -> dict[str, Any]:
    raw_agent = _text(finding.get("agent"))
    if report_key != "synthesis":
        key = REPORT_AGENT[report_key]
        label = tr(lang, f"agent.{key}") if key in SUPPORTED_AGENTS else key
        return {"key": key, "keys": [key], "raw": raw_agent or key, "label": label}
    raw_agents = finding.get("agents")
    if isinstance(raw_agents, list) and raw_agents:
        labels: list[str] = []
        keys: list[str] = []
        for item in raw_agents:
            text = _text(item)
            key = _agent_key_from_raw(text)
            keys.append(key)
            labels.append(tr(lang, f"agent.{key}") if key in SUPPORTED_AGENTS else text)
        unique_keys = list(dict.fromkeys(keys))
        unique_labels = list(dict.fromkeys(label for label in labels if label))
        agent_key = unique_keys[0] if len(unique_keys) == 1 else "synthesizer"
        return {
            "key": agent_key,
            "keys": unique_keys,
            "raw": _text(raw_agents[0]),
            "label": ", ".join(unique_labels) or tr(lang, "agent.synthesizer"),
        }
    key = _agent_key_from_raw(raw_agent) if raw_agent else "synthesizer"
    if key in SUPPORTED_AGENTS:
        return {
            "key": key,
            "keys": [key],
            "raw": raw_agent or key,
            "label": tr(lang, f"agent.{key}"),
        }
    return {
        "key": key,
        "keys": [key],
        "raw": raw_agent,
        "label": raw_agent or tr(lang, "agent.synthesizer"),
    }


def _build_issue(report_key: str, finding: dict[str, Any], lang: str) -> dict[str, Any]:
    full_lang = normalize_language(lang)
    is_synthesis = report_key == "synthesis"
    domain = (
        _domain_from_agents(finding.get("agents"))
        if is_synthesis
        else REPORT_DOMAIN[report_key]
    )
    if domain not in SUPPORTED_DOMAINS:
        domain = "unknown"
    category_raw = _text(finding.get("category"))
    if not category_raw:
        category_raw = "synthesis" if is_synthesis else "unknown"
    category_label = _category_label(lang, category_raw)
    title = _text(finding.get("title")) or category_label or tr(lang, "issue.untitled")

    files_raw = finding.get("files")
    files = (
        [_text(item) for item in files_raw if _text(item)]
        if isinstance(files_raw, list)
        else []
    )
    file_path = _text(finding.get("file"))
    if not file_path and files:
        file_path = files[0]
    if file_path and file_path not in files:
        files.insert(0, file_path)
    line = _positive_int(finding.get("line"))
    end_line = _positive_int(finding.get("end_line"))

    severity = _map_severity(finding.get("severity"))
    scope, status = _map_scope(finding.get("status"))

    original_description = _text(finding.get("description")) or None
    original_explanation = _text(finding.get("explanation")) or None
    original_recommendation = _text(finding.get("recommendation")) or None
    original_impact = _text(finding.get("impact")) or None

    explain_domain = (
        domain
        if domain in ("security", "quality", "dependencies", "synthesis")
        else "unknown"
    )
    explanation = tr(lang, f"explain.{explain_domain}")
    if is_synthesis and original_impact:
        consequence = (
            original_impact
            if full_lang == "fr"
            else tr(lang, "consequence.synthesis")
        )
    else:
        consequence = tr(lang, f"consequence.{explain_domain}")
    if full_lang == "fr" and original_recommendation:
        recommendation = original_recommendation
        recommendation_is_original = True
    else:
        fallback_key = (
            "fallback.recommendation.remark" if severity == "remark" else "fallback.recommendation"
        )
        recommendation = tr(lang, fallback_key)
        recommendation_is_original = False

    evidence = _text(finding.get("evidence"))
    base_state = _text(finding.get("base_state"))
    head_state = _text(finding.get("head_state"))
    finding_ids_raw = finding.get("finding_ids")
    finding_ids = (
        [_text(item) for item in finding_ids_raw if _text(item)]
        if isinstance(finding_ids_raw, list)
        else []
    )
    key_material = "|".join(
        [file_path, str(line or ""), title, original_description or "", category_raw]
    )
    issue_id = _issue_id(report_key, finding, key_material)
    agent = _agent_info(report_key, finding, lang)
    has_dynamic_original = bool(
        original_description or original_explanation or original_recommendation or original_impact
    )
    translation_note = (
        tr(lang, "translation.original_note")
        if full_lang != "fr" and has_dynamic_original
        else None
    )
    return {
        "id": issue_id,
        "report_type": report_key,
        "domain": domain,
        "domain_label": (
            tr(lang, f"category.{domain}")
            if f"category.{domain}" in _texts(lang)
            else ""
        ),
        "title": title,
        "severity": severity,
        "severity_label": tr(lang, f"severity.{severity}"),
        "severity_hint": tr(lang, f"severity.{severity}.hint"),
        "scope": scope,
        "status": status,
        "status_label": tr(lang, f"finding.{status}"),
        "file": file_path,
        "files": files,
        "line": line,
        "end_line": end_line,
        "category": category_raw,
        "category_label": category_label,
        "explanation": explanation,
        "consequence": consequence,
        "recommendation": recommendation,
        "recommendation_is_original": recommendation_is_original,
        "recommendation_is_generic": not recommendation_is_original,
        "recommendation_original": original_recommendation,
        "source_description": original_description,
        "source_explanation": original_explanation,
        "source_impact": original_impact,
        "translation_note": translation_note,
        "agent": agent,
        "agent_label": agent["label"],
        "evidence": evidence,
        "base_state": base_state,
        "head_state": head_state,
        "finding_ids": finding_ids,
        "confidence": _text(finding.get("confidence")),
        "fingerprint": _text(finding.get("fingerprint")),
        "language": _text(finding.get("language")) or _text(finding.get("file_language")),
        "tool": _text(finding.get("tool")),
    }


def _issues_for_report(
    report_key: str, raw: dict[str, Any] | None, lang: str
) -> list[dict[str, Any]]:
    if not isinstance(raw, dict):
        return []
    issues: list[dict[str, Any]] = []
    seen: set[tuple[str, str, int | None, str]] = set()
    for finding in _raw_findings(report_key, raw):
        issue = _build_issue(report_key, finding, lang)
        marker = (issue["id"], issue["file"], issue["line"], issue["title"])
        if marker in seen:
            continue
        seen.add(marker)
        issues.append(issue)
    issues.sort(
        key=lambda item: (
            _SEVERITY_ORDER.get(item["severity"], 9),
            _SCOPE_ORDER.get(item["scope"], 9),
            item["file"] or "",
            item["line"] or 0,
            item["title"],
        )
    )
    return issues


def _empty_counts() -> dict[str, int]:
    return {
        "critical": 0,
        "important": 0,
        "remarks": 0,
        "unclassified": 0,
        "total": 0,
        "active": 0,
        "new": 0,
        "modified": 0,
        "fixed": 0,
        "existing": 0,
        "unknown_scope": 0,
        "all": 0,
    }


def _counts(issues: list[dict[str, Any]]) -> dict[str, int]:
    counts = _empty_counts()
    counts["all"] = len(issues)
    for issue in issues:
        scope = issue["scope"]
        if scope == "active":
            counts["total"] += 1
            counts["active"] += 1
            status = issue.get("status")
            if status in ("new", "modified"):
                counts[status] += 1
            severity = issue["severity"]
            if severity == "critical":
                counts["critical"] += 1
            elif severity == "important":
                counts["important"] += 1
            elif severity == "remark":
                counts["remarks"] += 1
            else:
                counts["unclassified"] += 1
        elif scope == "fixed":
            counts["fixed"] += 1
        elif scope == "existing":
            counts["existing"] += 1
        else:
            counts["unknown_scope"] += 1
    return counts


def _status_breakdown(counts: dict[str, int]) -> dict[str, int]:
    return {
        "new": counts.get("new", 0),
        "modified": counts.get("modified", 0),
        "existing": counts.get("existing", 0),
        "fixed": counts.get("fixed", 0),
        "unknown": counts.get("unknown_scope", 0),
    }


def _group_distribution(
    issues: list[dict[str, Any]], field: str, keys: tuple[str, ...]
) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for key in keys:
        if field == "severity":
            group = [item for item in issues if item["severity"] == key]
        elif field == "domain":
            group = [item for item in issues if item["domain"] == key]
        else:
            group = [item for item in issues if item["agent"]["key"] == key]
        counts = _counts(group)
        prefix = {"severity": "severity", "domain": "category", "agent": "agent"}[field]
        result[key] = {
            "label_key": f"{prefix}.{key}",
            "counts": counts,
            "status_counts": _status_breakdown(counts),
        }
    return result


def _load_report(registry: JobRegistry, job_id: str, report_key: str) -> dict[str, Any]:
    path = registry.report_file(job_id, report_key)
    if path is None:
        return {"key": report_key, "status": "missing", "raw": None}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"key": report_key, "status": "error", "raw": None}
    if not isinstance(data, dict):
        return {"key": report_key, "status": "error", "raw": None}
    return {"key": report_key, "status": "available", "raw": data}


def _report_degraded_markers(report_key: str, report: dict[str, Any], job: dict[str, Any]) -> bool:
    agent_name = REPORT_AGENT[report_key]
    degraded = {str(item) for item in (job.get("degraded_agents") or [])}
    raw = report.get("raw")
    if isinstance(raw, dict):
        extra = raw.get("degraded_agents")
        if isinstance(extra, list):
            degraded.update(str(item) for item in extra)
        errors = raw.get("agent_errors")
        if isinstance(errors, list):
            for entry in errors:
                if isinstance(entry, dict) and str(entry.get("agent") or "") == agent_name:
                    degraded.add(agent_name)
    return agent_name in degraded


def _agent_status(report_key: str, report: dict[str, Any], job: dict[str, Any]) -> str:
    status = report["status"]
    if status == "error":
        return "failed"
    if status == "missing":
        return "missing"
    if _report_degraded_markers(report_key, report, job):
        return "degraded"
    return "completed"


def _report_status(report_key: str, report: dict[str, Any], job: dict[str, Any]) -> str:
    if report["status"] == "missing":
        return "missing"
    if report["status"] == "error":
        return "error"
    agent_status = _agent_status(report_key, report, job)
    if agent_status in ("degraded", "failed"):
        return "partial"
    return "available"


def _category_summary(lang: str, domain: str, counts: dict[str, int], partial: bool) -> str:
    if counts["total"] > 0:
        return tr(
            lang,
            f"summary.{domain}.active",
            active=counts["total"],
            fixed=counts["fixed"],
            existing=counts["existing"],
        )
    base = tr(
        lang,
        "summary.category.none_active",
        fixed=counts["fixed"],
        existing=counts["existing"],
    )
    if partial:
        return f"{tr(lang, 'summary.category.partial')} {base}"
    return base


def _category_state(
    report: dict[str, Any], job: dict[str, Any], active_count: int, partial: bool
) -> str:
    job_status = str(job.get("status") or "")
    if report["status"] == "error":
        return "error"
    if report["status"] == "missing":
        return "pending" if job_status in ("queued", "running") else "unavailable"
    if job_status in ("queued", "running") and active_count == 0:
        return "pending"
    if active_count > 0:
        return "issues"
    if partial:
        return "partial"
    return "good"


def _state_label(lang: str, state: str, job: dict[str, Any]) -> str:
    mapping = {
        "issues": "status.attention_required",
        "good": "good.title",
        "partial": "report.status.partial",
        "unavailable": "report.status.missing",
        "error": "report.status.error",
    }
    if state == "pending":
        key = "job.running" if job.get("status") == "running" else "job.queued"
        return tr(lang, key)
    return tr(lang, mapping.get(state, "report.status.missing"))


def _categories(
    lang: str,
    job: dict[str, Any],
    reports: dict[str, dict[str, Any]],
    global_issues: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for domain, report_key in CATEGORY_REPORTS:
        report = reports[report_key]
        issues = [issue for issue in global_issues if issue["domain"] == domain]
        counts = _counts(issues)
        partial = _report_status(report_key, report, job) != "available"
        state = _category_state(report, job, counts["total"], partial)
        if state == "pending":
            summary = tr(lang, "summary.category.pending")
        elif state in ("unavailable", "error"):
            summary = tr(lang, "summary.category.unavailable")
        elif report["status"] == "missing":
            summary = tr(lang, "summary.category.unavailable")
        else:
            summary = _category_summary(lang, domain, counts, partial)
        result.append(
            {
                "key": domain,
                "label": tr(lang, f"category.{domain}"),
                "report_type": report_key,
                "state": state,
                "state_label": _state_label(lang, state, job),
                "summary": summary,
                "counts": counts,
                "active_count": counts["total"],
                "partial": partial,
                "issues_filter": domain,
                "report_available": report["status"] == "available",
            }
        )
    return result


def _collect_section_files(
    report_key: str, raw: dict[str, Any], issues: list[dict[str, Any]]
) -> list[str]:
    files: list[str] = []
    for issue in issues:
        for path in issue["files"]:
            if path and path not in files:
                files.append(path)
    if report_key == "dependency":
        inner = _unwrap_report(report_key, raw)
        impact = inner.get("impact")
        if isinstance(impact, dict) and isinstance(impact.get("changed_files"), list):
            for item in impact["changed_files"]:
                path = _text(item)
                if path and path not in files:
                    files.append(path)
        structural = inner.get("structural_changes")
        if isinstance(structural, dict):
            for field in ("added_files", "removed_files"):
                values = structural.get(field)
                if isinstance(values, list):
                    for item in values:
                        path = _text(item)
                        if path and path not in files:
                            files.append(path)
    return files


def _source_recommendations(
    report_key: str, raw: dict[str, Any], issues: list[dict[str, Any]]
) -> list[str]:
    recommendations: list[str] = []
    if report_key == "synthesis":
        inner = _unwrap_report(report_key, raw)
        values = inner.get("recommendations") or raw.get("recommendations")
        if isinstance(values, list):
            for item in values:
                text = _text(item)
                if text and text not in recommendations:
                    recommendations.append(text)
        return recommendations
    for issue in issues:
        text = issue["recommendation_original"] or issue["recommendation"]
        if text and text not in recommendations:
            recommendations.append(text)
    return recommendations


def _technical_payload(
    report_key: str,
    report: dict[str, Any],
    issues: list[dict[str, Any]],
    include_raw: bool,
) -> dict[str, Any]:
    raw = report.get("raw")
    if not isinstance(raw, dict):
        return {"available": False}
    inner = _unwrap_report(report_key, raw)
    metadata: dict[str, Any] = {}
    meta_keys = (
        "agent",
        "audit_agent",
        "tool",
        "tool_versions",
        "generated_at",
        "analyzed_at",
        "base_commit",
        "head_commit",
        "repository",
        "pr_url",
        "changed_files_count",
        "duration_seconds",
        "llm_calls",
        "status",
        "decision",
        "risk_level",
        "rules_executed",
    )
    for key in meta_keys:
        if key in raw:
            metadata[key] = _clean(raw[key])
        elif key in inner:
            metadata[key] = _clean(inner[key])
    metric_keys = (
        "base_stats",
        "head_stats",
        "impact",
        "new_external_modules",
        "structural_changes",
        "unsupported_languages",
        "skipped_files",
        "warnings",
        "files_analyzed",
        "languages_analyzed",
        "parse_errors",
        "analysis_errors",
        "rules_executed",
        "total_findings",
        "new_findings",
        "modified_findings",
        "existing_findings",
        "fixed_findings",
        "agent_coverage",
        "limitations",
        "strengths",
        "key_risks",
        "decision",
        "risk_level",
    )
    metrics: dict[str, Any] = {}
    for key in metric_keys:
        if key in inner:
            metrics[key] = _clean(inner[key])
        elif key in raw:
            metrics[key] = _clean(raw[key])
    agent_ids: list[str] = []
    if _text(raw.get("agent")):
        agent_ids.append(_text(raw.get("agent")))
    for issue in issues:
        raw_agent = issue["agent"]["raw"]
        if raw_agent and raw_agent not in agent_ids:
            agent_ids.append(raw_agent)
        if issue["agent"]["key"] and issue["agent"]["key"] not in agent_ids:
            agent_ids.append(issue["agent"]["key"])
    limitations: list[str] = []
    for source in (inner.get("limitations"), raw.get("limitations")):
        if isinstance(source, list):
            for item in source:
                text = _text(item)
                if text and text not in limitations:
                    limitations.append(text)
        elif isinstance(source, str) and source.strip():
            text = _text(source)
            if text not in limitations:
                limitations.append(text)
    warnings = inner.get("warnings", raw.get("warnings"))
    if isinstance(warnings, list):
        for item in warnings:
            text = _text(item)
            if text and text not in limitations:
                limitations.append(text)
    payload: dict[str, Any] = {
        "available": True,
        "agent_ids": agent_ids,
        "metadata": metadata,
        "metrics": metrics,
        "limitations": limitations,
        "base_commit": _text(raw.get("base_commit") or inner.get("base_commit")),
        "head_commit": _text(raw.get("head_commit") or inner.get("head_commit")),
        "changed_files_count": _positive_int(
            raw.get("changed_files_count", inner.get("changed_files_count"))
        ),
    }
    if include_raw:
        payload["raw"] = _clean(mask_finding_payload(raw))
    return payload


def _nonneg_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def _pick_coverage_value(inner: dict[str, Any], raw: dict[str, Any], key: str) -> Any:
    if key in inner:
        return inner[key]
    if key in raw:
        return raw[key]
    return None


def _text_list(value: Any) -> list[str] | None:
    if not isinstance(value, list):
        return None
    return [_text(item) for item in value if _text(item)]


def _report_coverage(
    report_key: str, report: dict[str, Any], job: dict[str, Any]
) -> dict[str, Any]:
    raw = report.get("raw")
    raw_dict = raw if isinstance(raw, dict) else {}
    inner = _unwrap_report(report_key, raw_dict) if raw_dict else {}
    report_status = _report_status(report_key, report, job)
    agent_status = _agent_status(report_key, report, job)
    available = bool(raw_dict)
    files_analyzed = (
        _nonneg_int(_pick_coverage_value(inner, raw_dict, "files_analyzed"))
        if available
        else None
    )
    languages = _text_list(_pick_coverage_value(inner, raw_dict, "languages_analyzed"))
    unsupported_raw = _pick_coverage_value(inner, raw_dict, "unsupported_languages")
    unsupported = _clean(unsupported_raw) if unsupported_raw is not None else None
    parse_errors = _text_list(_pick_coverage_value(inner, raw_dict, "parse_errors"))
    analysis_errors = _text_list(_pick_coverage_value(inner, raw_dict, "analysis_errors"))
    warnings = _text_list(_pick_coverage_value(inner, raw_dict, "warnings"))
    skipped_files = _text_list(_pick_coverage_value(inner, raw_dict, "skipped_files"))
    limitations: list[str] = []
    for container in (inner, raw_dict):
        source = container.get("limitations")
        if isinstance(source, list):
            for item in source:
                text = _text(item)
                if text and text not in limitations:
                    limitations.append(text)
        elif isinstance(source, str) and source.strip():
            text = _text(source)
            if text not in limitations:
                limitations.append(text)
    fields = {
        "files_analyzed": files_analyzed,
        "languages_analyzed": languages,
        "unsupported_languages": unsupported,
        "parse_errors": parse_errors,
        "analysis_errors": analysis_errors,
        "warnings": warnings,
        "skipped_files": skipped_files,
    }
    return {
        "report_key": report_key,
        "agent": REPORT_AGENT[report_key],
        "agent_label_key": f"agent.{REPORT_AGENT[report_key]}",
        "status": report_status,
        "agent_status": agent_status,
        "degraded": bool(available and _report_degraded_markers(report_key, report, job)),
        "available": available,
        **fields,
        "available_fields": [key for key, value in fields.items() if value is not None],
        "limitations": limitations,
    }


def _review_coverage_metadata(
    registry: JobRegistry, job_id: str
) -> dict[str, Any]:
    empty = {
        "available": False,
        "status": None,
        "generated_at": None,
        "coverage": None,
        "limitations": None,
        "agents_executed": None,
        "degraded_agents": None,
        "agent_errors": None,
    }
    reader = getattr(registry, "review_file", None)
    if not callable(reader):
        return empty
    path = reader(job_id)
    if path is None:
        return empty
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return empty
    if not isinstance(data, dict):
        return empty
    coverage = data.get("coverage")
    return {
        "available": True,
        "status": _text(data.get("status")) or None,
        "generated_at": _text(data.get("generated_at")) or None,
        "coverage": _clean(coverage) if isinstance(coverage, list) else None,
        "limitations": _text_list(data.get("limitations")),
        "agents_executed": _text_list(data.get("agents_executed")),
        "degraded_agents": _text_list(data.get("degraded_agents")),
        "agent_errors": _clean(data.get("agent_errors"))
        if isinstance(data.get("agent_errors"), list)
        else None,
    }


def _coverage_payload(
    registry: JobRegistry,
    job: dict[str, Any],
    reports: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    agents = [_report_coverage(key, reports[key], job) for key in REPORT_ORDER]
    limitations: list[str] = []
    for agent in agents:
        for item in agent["limitations"]:
            if item not in limitations:
                limitations.append(item)
    review = _review_coverage_metadata(registry, job["id"])
    if review["limitations"]:
        for item in review["limitations"]:
            if item not in limitations:
                limitations.append(item)
    return {
        "available": review["available"] or any(agent["available"] for agent in agents),
        "partial": any(agent["status"] != "available" for agent in agents),
        "agents": agents,
        "by_report": {agent["report_key"]: agent for agent in agents},
        "review": review,
        "limitations": limitations,
    }


def _section_summary(
    lang: str,
    report_key: str,
    report: dict[str, Any],
    counts: dict[str, int],
    partial: bool,
) -> str:
    if report["status"] == "missing":
        return tr(lang, "report.unavailable")
    if report["status"] == "error":
        return tr(lang, "report.unreadable")
    raw = report.get("raw")
    source = _source_summary(report_key, raw) if isinstance(raw, dict) else ""
    if normalize_language(lang) == "fr" and source:
        return source
    if report_key == "synthesis":
        return tr(
            lang,
            "summary.synthesis",
            critical=counts["critical"],
            important=counts["important"],
            remarks=counts["remarks"],
        )
    domain = REPORT_DOMAIN[report_key]
    return _category_summary(lang, domain, counts, partial)


def _report_section(
    lang: str,
    report_key: str,
    report: dict[str, Any],
    issues: list[dict[str, Any]],
    counts: dict[str, int],
    job: dict[str, Any],
    include_raw: bool,
    *,
    global_counts: dict[str, int] | None = None,
) -> dict[str, Any]:
    report_status = _report_status(report_key, report, job)
    agent_status = _agent_status(report_key, report, job)
    raw = report.get("raw")
    raw_dict = raw if isinstance(raw, dict) else {}
    partial = report_status != "available"
    source_summary = _source_summary(report_key, raw_dict) if raw_dict else ""
    if report["status"] == "missing":
        primary_summary = tr(lang, "report.unavailable")
    elif report["status"] == "error":
        primary_summary = tr(lang, "report.unreadable")
    else:
        primary_summary = _section_summary(lang, report_key, report, counts, partial)
    recommendations = (
        _source_recommendations(report_key, raw_dict, issues) if raw_dict else []
    )
    inner = _unwrap_report(report_key, raw_dict) if raw_dict else {}
    key_risks = inner.get("key_risks") if isinstance(inner.get("key_risks"), list) else []
    strengths = inner.get("strengths") if isinstance(inner.get("strengths"), list) else []
    key_risks_text = [_text(item) for item in key_risks if _text(item)]
    strengths_text = [_text(item) for item in strengths if _text(item)]
    decision_raw = _text(inner.get("decision") or raw_dict.get("decision"))
    risk_raw = _text(inner.get("risk_level") or raw_dict.get("risk_level")).lower()
    decision_label = (
        tr(lang, f"decision.{decision_raw}")
        if f"decision.{decision_raw}" in _texts(lang)
        else tr(lang, "decision.unknown")
    )
    risk_label = (
        tr(lang, f"risk.{risk_raw}")
        if f"risk.{risk_raw}" in _texts(lang)
        else tr(lang, "risk.unknown")
    )
    translation_note = None
    if normalize_language(lang) != "fr" and (
        source_summary or recommendations or key_risks_text or strengths_text
    ):
        translation_note = tr(lang, "translation.original_note")
    code_excerpts: list[dict[str, Any]] = []
    for issue in issues:
        if issue["evidence"]:
            code_excerpts.append(
                {
                    "file": issue["file"],
                    "line": issue["line"],
                    "end_line": issue["end_line"],
                    "title": issue["title"],
                    "text": issue["evidence"],
                }
            )
            if len(code_excerpts) >= 20:
                break
    return {
        "key": report_key,
        "title": tr(lang, f"report.{REPORT_TITLE_KEY[report_key]}.title"),
        "description": tr(lang, f"report.{REPORT_TITLE_KEY[report_key]}.description"),
        "domain": REPORT_DOMAIN[report_key],
        "status": report_status,
        "status_label": tr(lang, f"report.status.{report_status}"),
        "agent_status": agent_status,
        "agent_status_label": tr(lang, f"agent_status.{agent_status}"),
        "partial": partial,
        "summary": primary_summary,
        "source_summary": source_summary,
        "translation_note": translation_note,
        "counts": counts,
        "status_counts": _status_breakdown(counts),
        "counts_scope": "correlated_findings" if report_key == "synthesis" else "report_findings",
        "global_counts": global_counts if report_key == "synthesis" else None,
        "coverage": _report_coverage(report_key, report, job),
        "findings": issues,
        "files": _collect_section_files(report_key, raw_dict, issues),
        "recommendations": recommendations,
        "key_risks": key_risks_text,
        "strengths": strengths_text,
        "decision": decision_raw or None,
        "decision_label": decision_label if decision_raw else None,
        "risk_level": risk_raw or None,
        "risk_label": risk_label if risk_raw else None,
        "technical": _technical_payload(report_key, report, issues, include_raw),
        "code_excerpts": code_excerpts,
        "downloads": {
            "json": f"/api/reviews/{job['id']}/reports/{report_key}"
            if report["status"] == "available"
            else None,
            "pdf": f"/api/reviews/{job['id']}/reports/{report_key}/pdf"
            if report["status"] == "available"
            else None,
        },
    }


def _global_section(
    lang: str,
    job: dict[str, Any],
    reports: dict[str, dict[str, Any]],
    issues: list[dict[str, Any]],
    counts: dict[str, int],
    distributions: dict[str, Any],
    coverage: dict[str, Any],
    sections: list[dict[str, Any]],
    include_raw: bool,
) -> dict[str, Any]:
    available_keys = [key for key in REPORT_ORDER if reports[key]["status"] == "available"]
    any_available = bool(available_keys)
    any_error = any(reports[key]["status"] == "error" for key in REPORT_ORDER)
    section_partial = any(section["partial"] for section in sections)
    if not any_available:
        status = "error" if any_error else "missing"
    elif section_partial or counts["unclassified"] > 0 or counts["unknown_scope"] > 0:
        status = "partial"
    else:
        status = "available"
    partial = status != "available"
    agent_status = (
        "completed"
        if any_available
        else ("failed" if status == "error" else "missing")
    )
    if status == "missing":
        summary = tr(lang, "report.unavailable")
    elif status == "error":
        summary = tr(lang, "report.unreadable")
    else:
        summary = tr(
            lang,
            "summary.global",
            critical=counts["critical"],
            important=counts["important"],
            remarks=counts["remarks"],
            active=counts["total"],
            new=counts["new"],
            modified=counts["modified"],
            fixed=counts["fixed"],
            existing=counts["existing"],
            unknown=counts["unknown_scope"],
            all=counts["all"],
        )
    files: list[str] = []
    recommendations: list[str] = []
    for section in sections:
        for path in section["files"]:
            if path and path not in files:
                files.append(path)
        for item in section["recommendations"]:
            if item and item not in recommendations:
                recommendations.append(item)
    synthesis = next((section for section in sections if section["key"] == "synthesis"), None)
    decision = synthesis.get("decision") if synthesis else None
    decision_label = synthesis.get("decision_label") if synthesis else None
    risk_level = synthesis.get("risk_level") if synthesis else None
    risk_label = synthesis.get("risk_label") if synthesis else None
    key_risks = synthesis.get("key_risks", []) if synthesis else []
    strengths = synthesis.get("strengths", []) if synthesis else []
    code_excerpts: list[dict[str, Any]] = []
    for issue in issues:
        if issue["evidence"]:
            code_excerpts.append(
                {
                    "file": issue["file"],
                    "line": issue["line"],
                    "end_line": issue["end_line"],
                    "title": issue["title"],
                    "text": issue["evidence"],
                }
            )
            if len(code_excerpts) >= 20:
                break
    agent_ids = [REPORT_AGENT[key] for key in available_keys]
    technical: dict[str, Any] = {
        "available": any_available,
        "agent_ids": agent_ids,
        "metadata": {
            "review_id": job.get("id"),
            "reports_available": available_keys,
            "derived": True,
        },
        "metrics": {
            "coverage": coverage,
            "distributions": distributions,
            "status_counts": _status_breakdown(counts),
        },
        "limitations": coverage["limitations"],
        "base_commit": "",
        "head_commit": "",
        "changed_files_count": None,
    }
    if include_raw:
        technical["raw"] = _clean(
            {
                "derived": True,
                "review": coverage["review"],
                "agents": coverage["agents"],
            }
        )
    return {
        "key": "global",
        "title": tr(lang, "report.global.title"),
        "description": tr(lang, "report.global.description"),
        "domain": "global",
        "status": status,
        "status_label": tr(lang, f"report.status.{status}"),
        "agent_status": agent_status,
        "agent_status_label": tr(lang, f"agent_status.{agent_status}"),
        "partial": partial,
        "summary": summary,
        "source_summary": "",
        "translation_note": None,
        "counts": counts,
        "status_counts": _status_breakdown(counts),
        "counts_scope": "all_findings",
        "global_counts": None,
        "distributions": distributions,
        "coverage": coverage,
        "findings": issues,
        "files": files,
        "recommendations": recommendations,
        "key_risks": key_risks,
        "strengths": strengths,
        "decision": decision,
        "decision_label": decision_label,
        "risk_level": risk_level,
        "risk_label": risk_label,
        "technical": technical,
        "code_excerpts": code_excerpts,
        "derived": True,
        "downloads": {
            "json": f"/api/reviews/{job['id']}/reports/global"
            if any_available
            else None,
            "pdf": f"/api/reviews/{job['id']}/reports/global/pdf"
            if any_available
            else None,
        },
    }


def _stage_label(lang: str, status: str) -> str:
    return tr(lang, f"stage.{status}")


def _notification_status(job: dict[str, Any]) -> str:
    if not job.get("notify_email"):
        return "disabled"
    raw = str(job.get("notification_status") or "pending")
    allowed = {"pending", "sending", "sent", "failed", "skipped", "disabled"}
    return raw if raw in allowed else "pending"


def _notification_payload(job: dict[str, Any], lang: str) -> dict[str, Any]:
    raw = _notification_status(job)
    mapping = {
        "pending": "pending",
        "sending": "in_progress",
        "sent": "done",
        "failed": "failed",
        "skipped": "skipped",
        "disabled": "skipped",
    }
    status = mapping[raw]
    email = _text(job.get("notify_email"))
    masked_email = None
    if email and "@" in email:
        local, domain = email.split("@", 1)
        masked_email = f"{local[:1]}***@{domain}"
    return {
        "requested": bool(job.get("notify_email")),
        "status": status,
        "status_label": _stage_label(lang, status),
        "email_masked": masked_email,
        "error": tr(lang, "error.notification_failed") if status == "failed" else None,
    }


def _dataset_payload(job: dict[str, Any], lang: str) -> dict[str, Any]:
    requested = bool(job.get("run_datasets"))
    raw = str(job.get("dataset_status") or ("pending" if requested else "disabled"))
    if not requested:
        return {"requested": False, "status": "skipped", "tasks": []}
    mapping = {
        "pending": "pending",
        "queued": "pending",
        "running": "in_progress",
        "done": "done",
        "partial": "partial",
        "error": "failed",
        "skipped": "skipped",
        "unavailable": "unavailable",
        "disabled": "skipped",
    }
    status = mapping.get(raw, "pending")
    tasks: list[dict[str, Any]] = []
    raw_tasks = job.get("dataset_tasks")
    if isinstance(raw_tasks, list):
        for entry in raw_tasks:
            if not isinstance(entry, dict):
                continue
            kind = _text(entry.get("task") or entry.get("kind"))
            task_status = _text(entry.get("status"))
            report_id = _text(entry.get("report_id"))
            if kind or report_id or task_status:
                tasks.append(
                    {
                        "kind": kind or None,
                        "status": task_status or "pending",
                        "report_id": report_id or None,
                    }
                )
    return {
        "requested": True,
        "status": status,
        "status_label": _stage_label(lang, status),
        "tasks": tasks,
        "error": tr(lang, "error.analysis_failed") if status == "failed" else None,
        "note": tr(lang, "note.dataset_independent"),
    }


def _build_stages(
    lang: str,
    job: dict[str, Any],
    reports: dict[str, dict[str, Any]],
) -> list[dict[str, str]]:
    job_status = str(job.get("status") or "queued")
    any_report_file = any(item["status"] in ("available", "error") for item in reports.values())
    stages: list[dict[str, str]] = []

    if job_status == "queued":
        fetch_status = "pending"
    elif any_report_file or job_status == "done":
        fetch_status = "done"
    elif job_status == "running":
        fetch_status = "in_progress"
    else:
        fetch_status = "failed"
    stages.append(
        {
            "key": "fetch_code",
            "label": tr(lang, "stage.fetch_code"),
            "status": fetch_status,
            "status_label": _stage_label(lang, fetch_status),
        }
    )

    agent_stages = (
        ("dependency_analysis", "dependency"),
        ("quality_analysis", "debt"),
        ("security_analysis", "security"),
    )
    for stage_key, report_key in agent_stages:
        report = reports[report_key]
        if job_status == "queued":
            status = "pending"
        elif report["status"] == "error":
            status = "failed"
        elif report["status"] == "available":
            status = (
                "partial"
                if _agent_status(report_key, report, job) in ("degraded", "failed")
                else "done"
            )
        elif job_status == "running":
            status = "pending"
        elif job_status == "done":
            status = "unavailable"
        else:
            status = "unavailable"
        stages.append(
            {
                "key": stage_key,
                "label": tr(lang, f"stage.{stage_key}"),
                "status": status,
                "status_label": _stage_label(lang, status),
            }
        )

    synthesis = reports["synthesis"]
    if job_status == "queued":
        final_status = "pending"
    elif synthesis["status"] == "error":
        final_status = "failed"
    elif synthesis["status"] == "available":
        final_status = (
            "partial"
            if _agent_status("synthesis", synthesis, job) in ("degraded", "failed")
            else "done"
        )
    elif job_status == "running":
        final_status = "pending"
    elif job_status == "done":
        final_status = "unavailable"
    else:
        final_status = "failed" if any_report_file else "unavailable"
    stages.append(
        {
            "key": "final_report",
            "label": tr(lang, "stage.final_report"),
            "status": final_status,
            "status_label": _stage_label(lang, final_status),
        }
    )

    notification = _notification_payload(job, lang)
    stages.append(
        {
            "key": "email_notification",
            "label": tr(lang, "stage.email_notification"),
            "status": notification["status"],
            "status_label": _stage_label(lang, notification["status"]),
        }
    )

    if job.get("run_datasets"):
        dataset = _dataset_payload(job, lang)
        stages.append(
            {
                "key": "dataset_evaluation",
                "label": tr(lang, "stage.dataset_evaluation"),
                "status": dataset["status"],
                "status_label": _stage_label(lang, dataset["status"]),
            }
        )
    return stages


def _overall_state(
    lang: str,
    job: dict[str, Any],
    reports: dict[str, dict[str, Any]],
    counts: dict[str, int],
) -> tuple[str, str, bool]:
    job_status = str(job.get("status") or "queued")
    if job_status in ("queued", "running"):
        return "in_progress", tr(lang, "rec.running"), False
    if job_status == "error":
        return "error", tr(lang, "rec.error"), True
    synth_report = reports["synthesis"]
    raw = synth_report.get("raw") if isinstance(synth_report.get("raw"), dict) else {}
    inner = _unwrap_report("synthesis", raw) if raw else {}
    decision = _text(inner.get("decision") or raw.get("decision")).lower()
    missing_or_error = any(item["status"] in ("missing", "error") for item in reports.values())
    degraded = any(
        _agent_status(key, reports[key], job) in ("degraded", "failed") for key in REPORT_NAMES
    )
    unclassified = counts["unclassified"] > 0 or counts["unknown_scope"] > 0
    partial = missing_or_error or degraded or unclassified
    if not any(item["status"] == "available" for item in reports.values()):
        return "incomplete", tr(lang, "rec.incomplete"), True
    if unclassified and counts["critical"] == 0 and counts["important"] == 0:
        return "incomplete", tr(lang, "rec.incomplete"), True
    if counts["critical"] > 0:
        return "attention_required", tr(lang, "rec.fix_critical"), partial
    if counts["important"] > 0:
        return "attention_required", tr(lang, "rec.fix_important"), partial
    if decision == "changes_required":
        return "attention_required", tr(lang, "rec.changes_required"), partial
    if decision == "human_review_required":
        return "attention_required", tr(lang, "rec.human_review"), partial
    if partial:
        return "incomplete", tr(lang, "rec.incomplete"), True
    if counts["remarks"] > 0:
        return "satisfactory", tr(lang, "rec.review_remarks"), False
    if decision == "acceptable":
        return "satisfactory", tr(lang, "rec.no_major"), False
    return "satisfactory", tr(lang, "rec.no_major"), False


def _public_error(job: dict[str, Any], lang: str) -> dict[str, str] | None:
    if job.get("status") != "error":
        return None
    if job.get("interrupted"):
        return {
            "code": "analysis_interrupted",
            "message": tr(lang, "error.analysis_interrupted"),
        }
    return {"code": "analysis_failed", "message": tr(lang, "error.analysis_failed")}


def _public_technical_overview(
    job: dict[str, Any], reports: dict[str, dict[str, Any]], global_issues: list[dict[str, Any]]
) -> dict[str, Any]:
    base_commit = head_commit = ""
    changed_files_count: int | None = None
    duration_seconds: Any = None
    for report in reports.values():
        raw = report.get("raw")
        if not isinstance(raw, dict):
            continue
        if not base_commit:
            base_commit = _text(raw.get("base_commit"))
        if not head_commit:
            head_commit = _text(raw.get("head_commit"))
        if changed_files_count is None:
            changed_files_count = _positive_int(raw.get("changed_files_count"))
        if duration_seconds is None and raw.get("duration_seconds") is not None:
            duration_seconds = _clean(raw.get("duration_seconds"))
    degraded = [_text(item) for item in (job.get("degraded_agents") or []) if _text(item)]
    agents = sorted(
        {
            issue["agent"]["key"]
            for issue in global_issues
            if issue["agent"]["key"] in SUPPORTED_AGENTS
        }
    )
    return {
        "job_id": job.get("id"),
        "base_commit": base_commit,
        "head_commit": head_commit,
        "changed_files_count": changed_files_count,
        "duration_seconds": duration_seconds,
        "llm_calls": _positive_int(job.get("llm_calls")) or 0,
        "no_llm": bool(job.get("no_llm")),
        "max_llm_calls": job.get("max_llm_calls"),
        "workspace_name": _text(job.get("workspace_name")),
        "degraded_agents": degraded,
        "agent_ids": agents,
    }


def empty_dashboard(lang: str = "fr") -> dict[str, Any]:
    full_lang = normalize_language(lang)
    counts = _empty_counts()
    reports = {key: {"key": key, "status": "missing", "raw": None} for key in REPORT_NAMES}
    job = {"id": None, "status": "none", "degraded_agents": []}
    categories = _categories(full_lang, job, reports, [])
    return {
        "review_id": None,
        "project": None,
        "project_name": None,
        "pr_url": None,
        "date": None,
        "status": "no_analysis",
        "status_label": tr(full_lang, "status.no_analysis"),
        "summary": counts,
        "status_counts": _status_breakdown(counts),
        "distributions": None,
        "coverage": None,
        "agents": [],
        "evolution": [],
        "summary_text": tr(full_lang, "rec.no_analysis"),
        "recommendation": tr(full_lang, "rec.no_analysis"),
        "partial": False,
        "categories": categories,
        "issue_count": 0,
        "issues_active_total": 0,
        "language": full_lang,
    }


def build_review_presentation(
    registry: JobRegistry,
    job: dict[str, Any],
    lang: str = "fr",
    *,
    include_raw: bool = True,
) -> dict[str, Any]:
    full_lang = normalize_language(lang)
    job_id = job["id"]
    reports = {key: _load_report(registry, job_id, key) for key in REPORT_NAMES}
    issues_by_report: dict[str, list[dict[str, Any]]] = {
        key: _issues_for_report(key, reports[key]["raw"], full_lang) for key in REPORT_NAMES
    }
    agent_issues: list[dict[str, Any]] = []
    for key in ("security", "debt", "dependency"):
        agent_issues.extend(issues_by_report[key])
    known_ids = {issue["id"] for issue in agent_issues if issue["id"]}
    global_issues = list(agent_issues)
    for issue in issues_by_report["synthesis"]:
        if issue["id"] in known_ids:
            continue
        global_issues.append(issue)
    global_issues.sort(
        key=lambda item: (
            _SEVERITY_ORDER.get(item["severity"], 9),
            _SCOPE_ORDER.get(item["scope"], 9),
            _REPORT_SORT.get(item["report_type"], 9),
            item["file"] or "",
            item["line"] or 0,
            item["title"],
        )
    )
    counts = _counts(global_issues)
    distributions = {
        "by_severity": _group_distribution(global_issues, "severity", _SEVERITY_KEYS),
        "by_domain": _group_distribution(global_issues, "domain", _DOMAIN_KEYS),
        "by_agent": _group_distribution(global_issues, "agent", _AGENT_KEYS),
    }
    coverage = _coverage_payload(registry, job, reports)
    overall, recommendation, partial = _overall_state(full_lang, job, reports, counts)
    project = _project_info(job)
    if overall == "in_progress":
        summary_text = tr(full_lang, "rec.running")
    elif overall == "error":
        summary_text = tr(full_lang, "rec.error")
    else:
        summary_text = tr(
            full_lang,
            "overall.summary",
            total=counts["total"],
            critical=counts["critical"],
            important=counts["important"],
            remarks=counts["remarks"],
        )
        if partial:
            summary_text = f"{summary_text} {tr(full_lang, 'summary.category.partial')}"
    categories = _categories(full_lang, job, reports, global_issues)
    raw_sections = [
        _report_section(
            full_lang,
            key,
            reports[key],
            issues_by_report[key],
            _counts(issues_by_report[key]),
            job,
            include_raw,
            global_counts=counts if key == "synthesis" else None,
        )
        for key in REPORT_ORDER
    ]
    global_section = _global_section(
        full_lang,
        job,
        reports,
        global_issues,
        counts,
        distributions,
        coverage,
        raw_sections,
        include_raw,
    )
    sections = [global_section, *raw_sections]
    stages = _build_stages(full_lang, job, reports)
    notification = _notification_payload(job, full_lang)
    dataset = _dataset_payload(job, full_lang)
    technical = _public_technical_overview(job, reports, global_issues)
    any_available = any(report["status"] == "available" for report in reports.values())
    review_id = job["id"]
    downloads = {
        "full_pdf": f"/api/reviews/{review_id}/reports/full/pdf" if any_available else None,
        "json_zip": f"/api/reviews/{review_id}/download" if any_available else None,
        "json": {
            "global": f"/api/reviews/{review_id}/reports/global" if any_available else None,
            **{
                key: f"/api/reviews/{review_id}/reports/{key}"
                if reports[key]["status"] == "available"
                else None
                for key in REPORT_ORDER
            },
        },
    }
    degraded_labels = [
        tr(full_lang, f"agent.{_agent_key_from_raw(name)}")
        if _agent_key_from_raw(name) in SUPPORTED_AGENTS
        else name
        for name in technical["degraded_agents"]
    ]
    technical["degraded_agents_labels"] = degraded_labels
    return {
        "id": review_id,
        "project": project,
        "project_name": project["name"],
        "pr_url": project["pr_url"],
        "slug": project["slug"],
        "date": _text(job.get("finished_at") or job.get("created_at")),
        "created_at": job.get("created_at"),
        "started_at": job.get("started_at"),
        "finished_at": job.get("finished_at"),
        "job_status": job.get("status"),
        "job_status_label": tr(
            full_lang, f"job.{job.get('status')}"
        )
        if f"job.{job.get('status')}" in _texts(full_lang)
        else str(job.get("status") or ""),
        "status": overall,
        "status_label": tr(full_lang, f"status.{overall}")
        if f"status.{overall}" in _texts(full_lang)
        else tr(full_lang, "status.incomplete"),
        "summary": counts,
        "status_counts": _status_breakdown(counts),
        "distributions": distributions,
        "coverage": coverage,
        "agents": [
            {
                "key": agent["agent"],
                "report_key": agent["report_key"],
                "label_key": agent["agent_label_key"],
                "status": agent["status"],
                "status_label": tr(full_lang, f"report.status.{agent['status']}"),
                "agent_status": agent["agent_status"],
                "agent_status_label": tr(full_lang, f"agent_status.{agent['agent_status']}"),
                "partial": agent["status"] != "available",
                "files_analyzed": agent["files_analyzed"],
                "findings_count": len(issues_by_report[agent["report_key"]]),
                "counts": _counts(issues_by_report[agent["report_key"]]),
                "degraded": agent["degraded"],
            }
            for agent in coverage["agents"]
        ],
        "summary_text": summary_text,
        "recommendation": recommendation,
        "partial": partial,
        "categories": categories,
        "issues": global_issues,
        "issue_count": len(global_issues),
        "issues_active_total": counts["total"],
        "reports": sections,
        "downloads": downloads,
        "stages": stages,
        "notification": notification,
        "dataset": dataset,
        "technical": technical,
        "degraded_agents": technical["degraded_agents"],
        "degraded_agents_labels": degraded_labels,
        "error": _public_error(job, full_lang),
        "language": full_lang,
    }


def _evolution_series(
    registry: JobRegistry,
    jobs: list[dict[str, Any]],
    lang: str,
    limit: int = 10,
) -> list[dict[str, Any]]:
    ordered = sorted(
        jobs, key=lambda item: (str(item.get("created_at") or ""), str(item.get("id") or ""))
    )[-limit:]
    series: list[dict[str, Any]] = []
    for item_job in ordered:
        project_name = _project_info(item_job)["name"]
        counts = _empty_counts()
        status = "in_progress"
        status_label = tr(lang, "status.in_progress")
        partial = False
        try:
            item_presentation = build_review_presentation(
                registry, item_job, lang, include_raw=False
            )
            project_name = item_presentation["project_name"]
            counts = item_presentation["summary"]
            status = item_presentation["status"]
            status_label = item_presentation["status_label"]
            partial = item_presentation["partial"]
        except Exception:  # noqa: BLE001 - une analyse ancienne illisible reste visible
            status = "error" if item_job.get("status") == "error" else "incomplete"
            status_label = tr(
                lang,
                "status.error" if status == "error" else "status.incomplete",
            )
            partial = True
        series.append(
            {
                "review_id": item_job.get("id"),
                "project_name": project_name,
                "date": _text(item_job.get("finished_at") or item_job.get("created_at")),
                "created_at": item_job.get("created_at"),
                "status": status,
                "status_label": status_label,
                "summary": counts,
                "status_counts": _status_breakdown(counts),
                "partial": partial,
            }
        )
    return series


def build_dashboard(
    registry: JobRegistry,
    job: dict[str, Any] | None,
    lang: str = "fr",
    *,
    jobs: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    full_lang = normalize_language(lang)
    if job is None:
        return empty_dashboard(full_lang)
    presentation = build_review_presentation(registry, job, full_lang, include_raw=False)
    history_jobs = jobs if jobs is not None else [job]
    return {
        "review_id": presentation["id"],
        "project": presentation["project"],
        "project_name": presentation["project_name"],
        "pr_url": presentation["pr_url"],
        "date": presentation["date"],
        "status": presentation["status"],
        "status_label": presentation["status_label"],
        "summary": presentation["summary"],
        "status_counts": presentation["status_counts"],
        "summary_text": presentation["summary_text"],
        "recommendation": presentation["recommendation"],
        "partial": presentation["partial"],
        "categories": presentation["categories"],
        "distributions": presentation["distributions"],
        "coverage": presentation["coverage"],
        "agents": presentation["agents"],
        "evolution": _evolution_series(registry, history_jobs, full_lang),
        "reports_summary": [
            {
                "key": section["key"],
                "title": section["title"],
                "status": section["status"],
                "status_label": section["status_label"],
                "partial": section["partial"],
                "counts": section["counts"],
            }
            for section in presentation["reports"]
        ],
        "issue_count": presentation["issue_count"],
        "issues_active_total": presentation["issues_active_total"],
        "degraded_agents_labels": presentation["degraded_agents_labels"],
        "error": presentation["error"],
        "language": full_lang,
    }


def build_status(registry: JobRegistry, job: dict[str, Any], lang: str = "fr") -> dict[str, Any]:
    full_lang = normalize_language(lang)
    presentation = build_review_presentation(registry, job, full_lang, include_raw=False)
    job_status = str(job.get("status") or "queued")
    return {
        "id": presentation["id"],
        "status": job_status,
        "status_label": presentation["job_status_label"],
        "progress": job.get("progress"),
        "pipeline_stage": job.get("pipeline_stage"),
        "project": presentation["project"],
        "project_name": presentation["project_name"],
        "overall_status": presentation["status"],
        "overall_status_label": presentation["status_label"],
        "summary": presentation["summary"],
        "status_counts": presentation["status_counts"],
        "summary_text": presentation["summary_text"],
        "recommendation": presentation["recommendation"],
        "partial": presentation["partial"],
        "stages": presentation["stages"],
        "notification": presentation["notification"],
        "dataset": presentation["dataset"],
        "error": presentation["error"],
        "created_at": presentation["created_at"],
        "started_at": presentation["started_at"],
        "finished_at": presentation["finished_at"],
        "language": full_lang,
    }


def _history_filter_values(filters: dict[str, Any] | None) -> dict[str, Any]:
    raw = filters if isinstance(filters, dict) else {}
    repository = _text(raw.get("repository") or raw.get("project")).lower()[:120]
    pr = _text(raw.get("pr") or raw.get("pr_number")).lower().lstrip("#")[:40]
    status = _text(raw.get("status")).lower()[:40]
    result = _text(raw.get("result")).lower()[:40]
    partial_raw = _text(raw.get("partial")).lower()
    if partial_raw in ("1", "true", "yes", "all"):
        partial: bool | None = True if partial_raw != "all" else None
    elif partial_raw in ("0", "false", "no"):
        partial = False
    else:
        partial = None
    date_from = _text(raw.get("date_from"))[:10]
    date_to = _text(raw.get("date_to"))[:10]
    return {
        "repository": repository,
        "pr": pr,
        "status": status,
        "result": result,
        "partial": partial,
        "date_from": date_from,
        "date_to": date_to,
    }


def build_notification_history(
    registry: JobRegistry,
    jobs: list[dict[str, Any]],
    lang: str = "fr",
    *,
    page: int = 1,
    page_size: int = 10,
) -> dict[str, Any]:
    full_lang = normalize_language(lang)
    try:
        current_page = max(1, int(page))
    except (TypeError, ValueError):
        current_page = 1
    try:
        size = int(page_size)
    except (TypeError, ValueError):
        size = 10
    size = min(100, max(1, size))
    status_map = {"sent": "sent", "failed": "failed", "pending": "pending", "sending": "pending"}
    items: list[dict[str, Any]] = []
    for job in jobs:
        if not job.get("notify_email"):
            continue
        raw_status = _notification_status(job)
        status = status_map.get(raw_status)
        if status is None:
            continue
        project_name = _project_info(job)["name"]
        try:
            presentation = build_review_presentation(
                registry, job, full_lang, include_raw=False
            )
            project_name = presentation["project_name"]
        except Exception:  # noqa: BLE001 - historique lisible même si le rapport est altéré
            pass
        date_value = _text(job.get("finished_at") or job.get("created_at"))
        items.append(
            {
                "review_id": str(job.get("id") or ""),
                "project_name": project_name,
                "date": date_value,
                "created_at": job.get("created_at"),
                "recipient_email_masked": mask_email(job.get("notify_email")),
                "type": "analysis_finished",
                "type_label": tr(full_lang, "notification.history.type_analysis"),
                "status": status,
                "status_label": tr(full_lang, f"notification.history.status_{status}"),
            }
        )
    items.sort(key=lambda item: (item["date"] or "", item["review_id"] or ""), reverse=True)
    total = len(items)
    total_pages = (total + size - 1) // size if total else 0
    if total_pages and current_page > total_pages:
        current_page = total_pages
    offset = (current_page - 1) * size
    return {
        "items": items[offset : offset + size],
        "total": total,
        "page": current_page,
        "page_size": size,
        "total_pages": total_pages,
    }


def build_history(
    registry: JobRegistry,
    lang: str = "fr",
    query: str | None = None,
    *,
    jobs: list[dict[str, Any]] | None = None,
    filters: dict[str, Any] | None = None,
    page: int = 1,
    page_size: int = 10,
) -> dict[str, Any]:
    full_lang = normalize_language(lang)
    needle = (query or "").strip().lower()
    active_filters = _history_filter_values(filters)
    try:
        current_page = max(1, int(page))
    except (TypeError, ValueError):
        current_page = 1
    try:
        size = int(page_size)
    except (TypeError, ValueError):
        size = 10
    size = min(100, max(1, size))
    items: list[dict[str, Any]] = []
    for job in (jobs if jobs is not None else registry.list_jobs()):
        summary_counts = _empty_counts()
        project_name = _project_info(job)["name"]
        status = "in_progress"
        status_label = tr(full_lang, "status.in_progress")
        recommendation = tr(full_lang, "rec.running")
        partial = False
        reports_available: list[str] = []
        degraded_labels: list[str] = []
        global_available = False
        try:
            presentation = build_review_presentation(
                registry, job, full_lang, include_raw=False
            )
            summary_counts = presentation["summary"]
            project_name = presentation["project_name"]
            status = presentation["status"]
            status_label = presentation["status_label"]
            recommendation = presentation["recommendation"]
            partial = presentation["partial"]
            degraded_labels = presentation["degraded_agents_labels"]
            reports_available = [
                key
                for key in REPORT_ORDER
                if presentation["downloads"]["json"].get(key)
            ]
            global_available = bool(presentation["downloads"]["json"].get("global"))
        except Exception:  # noqa: BLE001 - une analyse ancienne illisible ne bloque pas la liste
            status = "error" if job.get("status") == "error" else "incomplete"
            status_label = tr(
                full_lang,
                "status.error" if status == "error" else "status.incomplete",
            )
            recommendation = tr(full_lang, "rec.incomplete")
            partial = True
        job_id = job["id"]
        job_status = str(job.get("status") or "queued")
        item = {
            "id": job_id,
            "project_name": project_name,
            "pr_url": _text(job.get("pr_url")),
            "pr_number": _project_info(job)["pr_number"],
            "date": _text(job.get("finished_at") or job.get("created_at")),
            "created_at": job.get("created_at"),
            "job_status": job_status,
            "status": status,
            "status_label": status_label,
            "summary": summary_counts,
            "status_counts": _status_breakdown(summary_counts),
            "critical": summary_counts["critical"],
            "important": summary_counts["important"],
            "remarks": summary_counts["remarks"],
            "recommendation": recommendation,
            "partial": partial,
            "degraded_agents": [str(name) for name in (job.get("degraded_agents") or [])],
            "degraded_agents_labels": degraded_labels,
            "reports_available": reports_available,
            "global_available": global_available,
            "pdf_url": f"/api/reviews/{job_id}/reports/full/pdf"
            if reports_available
            else None,
            "reports_url": f"/reports?review={job_id}",
            "issues_url": f"/issues?review={job_id}",
        }
        haystack = " ".join(
            [
                str(item["project_name"] or ""),
                str(item["pr_url"] or ""),
                str(item["id"] or ""),
                str(job.get("slug") or ""),
            ]
        ).lower()
        if needle and needle not in haystack:
            continue
        if active_filters["repository"]:
            repo_needle = active_filters["repository"]
            if repo_needle not in haystack:
                continue
        if active_filters["pr"]:
            pr_needle = active_filters["pr"]
            pr_haystack = f"{item['pr_url'] or ''} {item['pr_number'] or ''}".lower()
            if pr_needle not in pr_haystack:
                continue
        if active_filters["status"] and job_status != active_filters["status"]:
            continue
        if active_filters["result"] and status != active_filters["result"]:
            continue
        if active_filters["partial"] is not None and partial is not active_filters["partial"]:
            continue
        item_date = str(item["date"] or "")[:10]
        if active_filters["date_from"] and item_date < active_filters["date_from"]:
            continue
        if active_filters["date_to"] and item_date > active_filters["date_to"]:
            continue
        items.append(item)
    items.sort(key=lambda item: (item["date"] or "", item["id"] or ""), reverse=True)
    total = len(items)
    total_pages = (total + size - 1) // size if total else 0
    if total_pages and current_page > total_pages:
        current_page = total_pages
    offset = (current_page - 1) * size
    paged_items = items[offset : offset + size]
    return {
        "items": paged_items,
        "total": total,
        "page": current_page,
        "page_size": size,
        "total_pages": total_pages,
        "query": query or "",
        "filters": {
            key: value for key, value in active_filters.items() if value not in ("", None)
        },
        "language": full_lang,
    }
