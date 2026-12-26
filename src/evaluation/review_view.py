"""Affichage lisible d'un dossier de rapports de revue (constats, explications, corrections)."""

from __future__ import annotations

from src.evaluation.review_acceptance import AGENTS, _findings

LABELS = {"dependency": "DÉPENDANCES", "debt": "DETTE TECHNIQUE", "security": "SÉCURITÉ"}


def _where(finding: dict) -> str:
    file, line, end = finding.get("file"), finding.get("line"), finding.get("end_line")
    if not file:
        return "(emplacement non précisé)"
    if line is None:
        return f"{file} (fichier)"
    return f"{file}:{line}" + (f"-{end}" if end and end != line else "")


def render_review(reports: dict, include_existing: bool = False) -> str:
    out: list[str] = []
    synthesis = reports.get("synthesis", {})
    result = synthesis.get("result", {})
    out += [
        "=" * 78,
        f"DÉCISION : {result.get('decision')}   |   RISQUE : {result.get('risk_level')}",
        f"Appels LLM : {synthesis.get('llm_calls')}   |   Agents dégradés : "
        f"{', '.join(synthesis.get('degraded_agents', [])) or 'aucun'}",
        "=" * 78,
        "",
        "RÉSUMÉ",
        result.get("executive_summary") or "(vide)",
    ]
    for agent in AGENTS:
        items = [
            f
            for f in _findings(reports, agent)
            if include_existing or f.get("status") != "EXISTING"
        ]
        out += ["", f"--- {LABELS[agent]} : {len(items)} constat(s) à examiner ---"]
        for f in items:
            out += [
                f"[{f.get('status')}/{f.get('severity')}] {f.get('title')}",
                f"  Où : {_where(f)}",
                f"  Explication : {f.get('explanation') or '(aucune)'}",
                f"  Correction proposée : {f.get('recommendation') or '(aucune)'}",
            ]
    out += ["", "--- SYNTHÈSE : constats corrélés ---"]
    for c in result.get("correlated_findings", []):
        out += [
            f"[{c.get('status')}/{c.get('severity')}] {c.get('title')}  ({', '.join(c.get('agents', []))})",  # noqa: E501
            f"  Fichiers : {', '.join(c.get('files', [])) or '-'}",
            *[f"  Preuve : {e}" for e in c.get("evidence", [])[:3]],
            f"  Impact : {c.get('impact')}",
            f"  Correction : {c.get('recommendation')}",
        ]
    out += ["", "RECOMMANDATIONS GLOBALES"] + [f"- {r}" for r in result.get("recommendations", [])]
    out += ["", "POINTS POSITIFS"] + [f"- {s}" for s in result.get("strengths", [])]
    out += ["", "LIMITES"] + [f"- {x}" for x in result.get("limitations", [])]
    return "\n".join(out)
