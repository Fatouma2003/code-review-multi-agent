"""Faits déterministes de la synthèse : ce que le LLM ne doit ni calculer ni contredire.

Le Synthétiseur laisse au LLM la corrélation, la déduplication et la rédaction. Tout ce qui est
mesurable à partir des rapports sources est calculé ici, en code :

- décomptes par agent, statut et gravité ;
- état de couverture de chaque agent (complet / partiel) et ses limites ;
- plancher de décision et de risque (le LLM peut être plus sévère, jamais plus indulgent) ;
- constats bloquants (NEW/MODIFIED de gravité élevée) qui ne doivent jamais être omis ;
- rapport de repli entièrement déterministe quand le LLM est indisponible ou invalide.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

AGENT_KEYS = ("dependency", "technical_debt", "security")
SEVERITY_ORDER = {"low": 0, "medium": 1, "high": 2, "critical": 3}
DECISION_ORDER = {"acceptable": 0, "human_review_required": 1, "changes_required": 2}
RISK_ORDER = {"low": 0, "medium": 1, "high": 2, "critical": 3}
STATUS_PRIORITY = {"new": 0, "modified": 1, "existing": 2, "fixed": 3}
ACTIVE_STATUSES = {"new", "modified"}

MAX_FIELD = 300


def _clip(value: Any, limit: int = MAX_FIELD) -> str:
    text = "" if value is None else str(value)
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _norm(value: Any) -> str:
    return str(value or "").strip().lower()


def unwrap(report: Any) -> dict:
    """Retourne le contenu d'un rapport (les rapports sauvegardés encapsulent dans « result »)."""
    if hasattr(report, "model_dump"):
        report = report.model_dump(mode="json")
    if not isinstance(report, Mapping):
        return {}
    inner = report.get("result")
    return dict(inner) if isinstance(inner, Mapping) else dict(report)


@dataclass
class SourceFinding:
    agent: str
    id: str
    severity: str
    status: str
    category: str
    title: str
    file: str | None
    line: int | None
    end_line: int | None
    description: str
    evidence: str
    explanation: str
    recommendation: str

    @property
    def blocking(self) -> bool:
        return self.status in ACTIVE_STATUSES and self.severity in {"high", "critical"}


@dataclass
class AgentFacts:
    agent: str
    findings: list[SourceFinding] = field(default_factory=list)
    files_analyzed: int | None = None
    partial_reasons: list[str] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)

    @property
    def status(self) -> str:
        return "partial" if self.partial_reasons else "completed"

    def count(self, status: str) -> int:
        return sum(1 for item in self.findings if item.status == status)


@dataclass
class Facts:
    agents: dict[str, AgentFacts]
    input_limitations: list[str] = field(default_factory=list)

    def all_findings(self) -> list[SourceFinding]:
        return [item for agent in self.agents.values() for item in agent.findings]

    @property
    def blocking(self) -> list[SourceFinding]:
        return [item for item in self.all_findings() if item.blocking]

    @property
    def incomplete(self) -> bool:
        return any(agent.partial_reasons for agent in self.agents.values())


def _findings_of(agent: str, report: dict) -> list[SourceFinding]:
    out: list[SourceFinding] = []
    for raw in report.get("findings") or []:
        if not isinstance(raw, Mapping):
            continue
        out.append(
            SourceFinding(
                agent=agent,
                id=str(raw.get("id", "")),
                severity=_norm(raw.get("severity")) or "low",
                status=_norm(raw.get("status")) or "existing",
                category=_clip(raw.get("category"), 80),
                title=_clip(raw.get("title"), 200),
                file=raw.get("file"),
                line=raw.get("line") if isinstance(raw.get("line"), int) else None,
                end_line=raw.get("end_line") if isinstance(raw.get("end_line"), int) else None,
                description=_clip(raw.get("description")),
                evidence=_clip(raw.get("evidence"), 200),
                explanation=_clip(raw.get("explanation")),
                recommendation=_clip(raw.get("recommendation"), 200),
            )
        )
    return out


def _normalize_status(raw: str) -> str:
    # « unknown » (ex. impact d'un fichier modifié) n'est ni nouveau ni préexistant : on le traite
    # comme préexistant pour les décomptes, en le signalant via la catégorie du constat.
    return raw if raw in STATUS_PRIORITY else "existing"


def build_facts(
    dependency_report: Any,
    debt_report: Any,
    security_report: Any,
    metadata: Mapping[str, Any] | None = None,
) -> Facts:
    reports = {
        "dependency": unwrap(dependency_report),
        "technical_debt": unwrap(debt_report),
        "security": unwrap(security_report),
    }
    agents: dict[str, AgentFacts] = {}
    for name, report in reports.items():
        facts = AgentFacts(agent=name, findings=_findings_of(name, report))
        for item in facts.findings:
            item.status = _normalize_status(item.status)

        files = report.get("files_analyzed")
        if not isinstance(files, int):
            stats = report.get("head_stats")
            files = stats.get("files") if isinstance(stats, Mapping) else None
        facts.files_analyzed = files if isinstance(files, int) else None

        for key, label in (
            ("analysis_errors", "erreur(s) d'analyse"),
            ("parse_errors", "fichier(s) avec erreur de syntaxe"),
            ("skipped_files", "fichier(s) ignoré(s)"),
        ):
            values = report.get(key)
            if values:
                facts.partial_reasons.append(f"{len(values)} {label}")
                facts.limitations.append(
                    f"{len(values)} {label} : " + ", ".join(map(str, values[:3]))
                )
        for warning in report.get("warnings") or []:
            facts.limitations.append(_clip(warning, 200))
            if any(k in str(warning) for k in ("partiel", "impossible", "indisponible")):
                facts.partial_reasons.append(_clip(warning, 120))

        unsupported = report.get("unsupported_languages")
        if unsupported:
            names = (
                list(unsupported.keys()) if isinstance(unsupported, Mapping) else list(unsupported)
            )
            facts.limitations.append(
                "Langages/extensions non analysés : " + ", ".join(map(str, names))
            )
        rules = report.get("rules_executed")
        if rules:
            facts.limitations.append("Règles exécutées : " + ", ".join(map(str, rules)))
        agents[name] = facts

    input_limitations: list[str] = []
    meta = dict(metadata or {})
    for key, label in (
        ("oversized_files", "fichier(s) trop volumineux non analysé(s)"),
        ("binary_files", "fichier(s) binaire(s) ignoré(s)"),
        ("extraction_errors", "fichier(s) illisible(s) (erreur d'extraction)"),
    ):
        values = meta.get(key)
        if values:
            sample = ", ".join(
                str(v.get("path", v)) if isinstance(v, Mapping) else str(v) for v in values[:3]
            )
            input_limitations.append(f"{len(values)} {label} : {sample}")
            for facts in agents.values():
                facts.partial_reasons.append(f"{len(values)} {label}")
    return Facts(agents=agents, input_limitations=input_limitations)


def decision_floor(facts: Facts) -> str:
    """Décision minimale imposée par les faits (le LLM peut être plus sévère, pas plus indulgent)."""  # noqa: E501
    blocking = facts.blocking
    if any(item.severity == "critical" for item in blocking):
        return "changes_required"
    if blocking or facts.incomplete:
        return "human_review_required"
    return "acceptable"


def risk_floor(facts: Facts) -> str:
    active = [i for i in facts.all_findings() if i.status in ACTIVE_STATUSES]
    if any(i.severity == "critical" for i in active):
        return "critical"
    if any(i.severity == "high" for i in active):
        return "high"
    if any(i.severity == "medium" for i in active) or facts.incomplete:
        return "medium"
    return "low"


def max_by(order: Mapping[str, int], *values: str) -> str:
    return max(values, key=lambda v: order.get(v, 0))


def _compact(item: SourceFinding, limit: int) -> dict[str, Any]:
    return {
        "id": item.id,
        "severity": item.severity,
        "status": item.status,
        "category": item.category,
        "title": item.title,
        "file": item.file,
        "line": item.line,
        "description": _clip(item.description, limit),
        "evidence": _clip(item.evidence, limit // 2),
        "explanation": _clip(item.explanation, limit),
    }


def compact_reports(
    facts: Facts,
    reports: Mapping[str, Any],
    max_existing: int = 15,
    max_active: int = 80,
    field_limit: int = MAX_FIELD,
) -> dict[str, Any]:
    """Version compacte des rapports pour le prompt : borne la taille, signale ce qui est omis."""
    compact: dict[str, Any] = {}
    for name, agent in facts.agents.items():
        raw = unwrap(reports[name])
        active = sorted(
            (i for i in agent.findings if i.status != "existing"),
            key=lambda i: (STATUS_PRIORITY[i.status], -SEVERITY_ORDER.get(i.severity, 0)),
        )
        existing = sorted(
            (i for i in agent.findings if i.status == "existing"),
            key=lambda i: -SEVERITY_ORDER.get(i.severity, 0),
        )
        shown = active[:max_active] + existing[:max_existing]
        entry: dict[str, Any] = {
            "summary": _clip(raw.get("summary"), 1200),
            "findings_total_in_source": len(agent.findings),
            "findings_by_status_in_source": {
                s: agent.count(s) for s in STATUS_PRIORITY if agent.count(s)
            },
            "findings_omitted_from_this_view": len(agent.findings) - len(shown),
            "findings": [_compact(i, field_limit) for i in shown],
            "coverage_status": agent.status,
            "coverage_issues": agent.partial_reasons,
            "files_analyzed": agent.files_analyzed,
            "limitations": agent.limitations[:8],
        }
        compact[name] = entry
    return compact


def location_of(item: SourceFinding) -> str | None:
    """Emplacement lisible d'un constat : « fichier:ligne » ou « fichier:début-fin »."""
    if not item.file:
        return None
    if item.line is None:
        return f"{item.file} (fichier)"
    if item.end_line and item.end_line != item.line:
        return f"{item.file}:{item.line}-{item.end_line}"
    return f"{item.file}:{item.line}"


def evidence_with_location(item: SourceFinding) -> list[str]:
    where = location_of(item)
    prefix = f"Emplacement : {where} (agent {item.agent}, {item.status})" if where else None
    return [e for e in [prefix, item.evidence] if e]


def _source_to_correlated(item: SourceFinding) -> dict[str, Any]:
    return {
        "agents": [item.agent],
        "title": item.title or item.category,
        "description": item.description or item.title,
        "files": [item.file] if item.file else [],
        "severity": item.severity if item.severity in SEVERITY_ORDER else "low",
        "status": item.status,
        "evidence": evidence_with_location(item),
        "impact": item.explanation or "Impact non précisé par l'agent source.",
        "recommendation": item.recommendation or "Examiner le constat.",
        "finding_ids": [item.id] if item.id else [],
    }


def correlated_from_sources(items: list[SourceFinding]) -> list[dict[str, Any]]:
    return [_source_to_correlated(item) for item in items]


def coverage_entries(facts: Facts) -> list[dict[str, Any]]:
    return [
        {
            "agent": name,
            "status": agent.status,
            "findings_count": len(agent.findings),
            "files_analyzed": agent.files_analyzed or 0,
            "limitations": agent.limitations[:8] + agent.partial_reasons[:3],
        }
        for name, agent in facts.agents.items()
    ]


def fallback_report(facts: Facts, reason: str, max_findings: int = 100) -> dict[str, Any]:
    """Synthèse 100 % déterministe, utilisée quand le LLM est indisponible ou invalide."""
    decision = decision_floor(facts)
    risk = risk_floor(facts)
    shown_items = sorted(
        (i for i in facts.all_findings() if i.status != "existing"),
        key=lambda i: (STATUS_PRIORITY[i.status], -SEVERITY_ORDER.get(i.severity, 0)),
    )[:max_findings]
    correlated = correlated_from_sources(shown_items)
    counts = {s: sum(1 for c in correlated if c["status"] == s) for s in STATUS_PRIORITY}
    total_existing = sum(1 for i in facts.all_findings() if i.status == "existing")
    new = sum(1 for i in facts.all_findings() if i.status == "new")
    modified = sum(1 for i in facts.all_findings() if i.status == "modified")
    fixed = sum(1 for i in facts.all_findings() if i.status == "fixed")
    summary = (
        f"Synthèse déterministe (LLM indisponible) : {new} constat(s) nouveau(x), {modified} "
        f"aggravé(s), {fixed} corrigé(s), {total_existing} préexistant(s) ; décision minimale "
        f"« {decision} »."
    )
    limitations = [
        f"Synthèse générée sans LLM (repli déterministe) : {reason}",
        "L'absence d'alerte ne prouve pas l'absence de problème.",
        *facts.input_limitations,
    ]
    if total_existing:
        limitations.append(
            f"{total_existing} constat(s) préexistant(s) non détaillé(s) dans cette synthèse."
        )
    return {
        "decision": decision,
        "risk_level": risk,
        "executive_summary": summary,
        "key_risks": [
            f"{c['severity']} - {c['title']}"
            for c in correlated
            if c["status"] in {"new", "modified"}
        ][:10],
        "strengths": [c["title"] for c in correlated if c["status"] == "fixed"][:10],
        "correlated_findings": correlated,
        "recommendations": list(dict.fromkeys(c["recommendation"] for c in correlated))[:10],
        "agent_coverage": coverage_entries(facts),
        "limitations": limitations,
        "total_findings": len(correlated),
        "new_findings": counts["new"],
        "modified_findings": counts["modified"],
        "existing_findings": counts["existing"],
        "fixed_findings": counts["fixed"],
    }
