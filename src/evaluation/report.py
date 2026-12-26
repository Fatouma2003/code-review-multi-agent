"""Écriture des rapports d'évaluation : JSON complet, résumé Markdown, CSV des appariements."""

from __future__ import annotations

import csv
import json
from pathlib import Path

_MATCH_COLUMNS = [
    "sample_id",
    "finding_id",
    "reference_index",
    "location_ok",
    "category_ok",
    "similarity",
    "score",
    "matched",
    "reason",
    "reference_id",
    "reference_message",
    "file_ok",
    "line_overlap_ok",
    "technical_relevance_ok",
    "competent_agent_ok",
    "semantic_similarity",
    "final_decision",
    "ambiguous",
    "satisfied_criteria",
    "unsatisfied_criteria",
    "evidence",
    "justification",
]


def _fmt(value) -> str:
    if value is None:
        return "n/d"
    if isinstance(value, bool):
        return "oui" if value else "non"
    if isinstance(value, float):
        return f"{value:.3f}"
    return str(value)


def _ci(report: dict, key: str) -> str:
    ci = report.get("confidence_intervals", {}).get(key)
    if not ci or ci.get("low") is None:
        return "n/d (données insuffisantes ou dénominateur nul)"
    return f"[{ci['low']:.3f} ; {ci['high']:.3f}]"


def _criteria_cell(values) -> str:
    return ";".join(str(v) for v in values or [])


def render_markdown(report: dict) -> str:
    meta = report["meta"]
    lines = [f"# Rapport d'évaluation — {meta['benchmark']}", ""]
    lines.append(f"Généré le {meta['generated_at']} — graine {meta['seed']}.")
    lines += ["", "## Échantillons", ""]
    for key, value in meta.get("counts", {}).items():
        lines.append(f"- {key} : {value}")

    definitions = meta.get("definitions")
    if definitions:
        lines += ["", "## Définitions", ""]
        for key, value in definitions.items():
            lines.append(f"- {key} : {value}")

    strategy = meta.get("matching_strategy") or meta.get("match_config")
    if strategy:
        lines += ["", "## Stratégie de matching", ""]
        for key, value in strategy.items():
            lines.append(f"- {key} : {value}")

    match_config = meta.get("match_config")
    if match_config:
        lines += ["", "### Seuils et options (définis avant l'évaluation)", ""]
        for key, value in match_config.items():
            lines.append(f"- {key} : {value}")

    ci_meta = meta.get("confidence_intervals_meta")
    if ci_meta:
        lines += ["", "## Intervalles de confiance bootstrap", ""]
        for key, value in ci_meta.items():
            lines.append(f"- {key} : {value}")

    comment = report.get("comment_level")
    if comment:
        overall = comment["overall"]
        lines += [
            "",
            "## Niveau commentaire (constats ↔ commentaires de référence)",
            "",
            f"- Rappel (tous les commentaires) : {_fmt(comment['recall_all_references'])} "
            f"IC95 {_ci(report, 'recall_all_references')}",
            f"- Rappel (commentaires adressables, n={comment['n_addressable_references']}) : "
            f"{_fmt(comment['recall_addressable_references'])} "
            f"IC95 {_ci(report, 'recall_addressable_references')}",
            f"- Précision (borne inférieure) : {_fmt(comment['precision_lower_bound'])} "
            f"IC95 {_ci(report, 'precision_lower_bound')}",
            f"- F1 : {_fmt(overall['f1'])} (TP={overall['tp']}, FP={overall['fp']}, "
            f"FN={overall['fn']})",
            f"- Commentaires non couverts par les compétences des agents : "
            f"{comment.get('n_non_addressable_references', 'n/d')}",
            f"- Faux positifs (constats non appariés, borne basse) : "
            f"{comment.get('false_positives', 'n/d')} ; faux négatifs (commentaires non "
            f"appariés) : {comment.get('false_negatives', 'n/d')} ; faux négatifs adressables : "
            f"{comment.get('addressable_false_negatives', 'n/d')}",
            f"- Paires ambiguës : {comment.get('ambiguous_pairs', 'n/d')} ; paires rejetées : "
            f"{comment.get('rejected_pairs', 'n/d')} ; associations examinées : "
            f"{comment.get('association_records', 'n/d')}",
            "",
            "| Catégorie | Références | Appariées | Rappel | Constats | Précision (borne inf.) |",
            "|---|---|---|---|---|---|",
        ]
        for name, row in comment["per_category"].items():
            lines.append(
                f"| {name} | {row['references']} | {row['matched_references']} | "
                f"{_fmt(row['recall'])} | {row['findings']} | "
                f"{_fmt(row['precision_lower_bound'])} |"
            )

    by_agent = report.get("comment_level_by_agent")
    if by_agent:
        lines += [
            "",
            "### Résultats par agent (matching recalculé sur ses propres constats)",
            "",
            "| Agent | Constats | Rappel global | Rappel adressable | Précision (borne inf.) | "
            "FP | FN | FN adressables | Ambiguës |",
            "|---|---|---|---|---|---|---|---|---|",
        ]
        for agent, row in by_agent.items():
            lines.append(
                f"| {agent} | {row.get('n_findings')} | "
                f"{_fmt(row.get('recall_all_references'))} | "
                f"{_fmt(row.get('recall_addressable_references'))} | "
                f"{_fmt(row.get('precision_lower_bound'))} | "
                f"{row.get('false_positives', 'n/d')} | {row.get('false_negatives', 'n/d')} | "
                f"{row.get('addressable_false_negatives', 'n/d')} | "
                f"{row.get('ambiguous_pairs', 'n/d')} |"
            )

    diagnostics = report.get("matching_diagnostics")
    if isinstance(diagnostics, dict) and diagnostics.get("global"):
        lines += ["", "## Diagnostic du matching", ""]
        for key, value in diagnostics["global"].items():
            lines.append(f"- {key} : {value}")

    quality = report.get("quality_estimation")
    if quality:
        confusion = quality["confusion"]
        lines += [
            "",
            "## Détection des hunks à commenter (quality estimation)",
            "",
            f"- n = {quality['n_samples']}, prévalence = {_fmt(quality['prevalence'])}, "
            f"taux d'alerte = {_fmt(quality['flag_rate'])}",
            f"- Exactitude {_fmt(quality['accuracy'])} — précision {_fmt(quality['precision'])} — "
            f"rappel {_fmt(quality['recall'])} — F1 {_fmt(quality['f1'])} — "
            f"MCC {_fmt(quality['mcc'])} — balanced accuracy "
            f"{_fmt(quality.get('balanced_accuracy'))}",
            f"- Matrice : TP={confusion['tp']} FP={confusion['fp']} FN={confusion['fn']} "
            f"TN={confusion['tn']}",
            f"- Référence « toujours positive » : F1 = "
            f"{_fmt(quality['baseline_always_flag']['f1'])}",
        ]
        per_class = quality.get("per_class") or report.get("per_class")
        if per_class:
            lines += [
                "",
                "| Classe | Support | Précision | Rappel | F1 |",
                "|---|---|---|---|---|",
            ]
            for name, row in per_class.items():
                lines.append(
                    f"| {name} | {row.get('support')} | {_fmt(row.get('precision'))} | "
                    f"{_fmt(row.get('recall'))} | {_fmt(row.get('f1'))} |"
                )
        baselines = quality.get("baselines")
        if baselines:
            lines += ["", "### Baselines simples", ""]
            for name, row in baselines.items():
                lines.append(
                    f"- {name} : exactitude={_fmt(row.get('accuracy'))}, "
                    f"précision={_fmt(row.get('precision'))}, rappel={_fmt(row.get('recall'))}, "
                    f"F1={_fmt(row.get('f1'))}, MCC={_fmt(row.get('mcc'))}"
                )

    metrics = report.get("metrics")
    if metrics and not quality:
        lines += ["", "## Métriques", ""]
        for key, value in metrics.items():
            lines.append(f"- {key} : {_fmt(value)}")

    subgroups = report.get("subgroups")
    if subgroups:
        lines += ["", "## Sous-groupes", ""]
        for dimension, block in subgroups.items():
            lines.append(f"### {dimension} — {block.get('definition', '')}")
            lines.append("")
            lines.append(
                "| Groupe | n | Prévalence | F1 | Rappel | Précision | MCC | "
                "Données suffisantes |"
            )
            lines.append("|---|---|---|---|---|---|---|---|")
            for name, row in block.get("groups", {}).items():
                lines.append(
                    f"| {name} | {row.get('n_samples')} | {_fmt(row.get('prevalence'))} | "
                    f"{_fmt(row.get('f1'))} | {_fmt(row.get('recall'))} | "
                    f"{_fmt(row.get('precision'))} | {_fmt(row.get('mcc'))} | "
                    f"{_fmt(row.get('sufficient_data'))} |"
                )

    ablations = report.get("ablations")
    if ablations:
        lines += ["", "## Ablations", ""]
        if not ablations.get("executed"):
            lines.append(f"- Non exécutées : {ablations.get('reason', 'non demandé')}")
        else:
            lines.append(f"- Méthode : {ablations.get('method')}")
            for key, value in ablations.get("conditions", {}).items():
                lines.append(f"- Condition {key} : {value}")
            lines += [
                "",
                "| Agent retiré | Agents actifs | n | F1 | MCC | Rappel | Précision | Durée (s) |",
                "|---|---|---|---|---|---|---|---|",
            ]
            for removed, row in ablations.get("results", {}).items():
                m = row.get("metrics") or {}
                lines.append(
                    f"| {removed} | {', '.join(row.get('active_agents', [])) or 'aucun'} | "
                    f"{m.get('n_samples', 'n/d')} | {_fmt(m.get('f1'))} | {_fmt(m.get('mcc'))} | "
                    f"{_fmt(m.get('recall'))} | {_fmt(m.get('precision'))} | "
                    f"{row.get('elapsed_seconds', 'n/d')} |"
                )

    plain = report.get("plain_language")
    if plain:
        lines += ["", "## Lecture pour utilisateur non expert", ""]
        for key in (
            "result",
            "meaning",
            "population_evaluated",
            "cases_excluded",
            "interpretation",
            "limitation",
            "examples",
        ):
            if key in plain:
                lines.append(f"- **{key}** : {plain[key]}")

    reference = report.get("reference_comparison")
    if reference:
        lines += ["", "## Comparaison à la référence", ""]
        for key, value in reference.items():
            lines.append(f"- {key} : {_fmt(value)}")

    lines += ["", "## Limites méthodologiques", ""]
    lines += [f"- {item}" for item in report.get("limitations", [])]
    return "\n".join(lines) + "\n"


def write_report(report: dict, output_dir: str | Path) -> dict[str, str]:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths = {
        "json": out / "results.json",
        "markdown": out / "summary.md",
        "matches": out / "matches.csv",
    }
    paths["json"].write_text(
        json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )
    paths["markdown"].write_text(render_markdown(report), encoding="utf-8")
    with paths["matches"].open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(_MATCH_COLUMNS)
        for sample in report.get("samples", []):
            for d in sample.get("decisions", []):
                writer.writerow(
                    [
                        d.get("sample_id", ""),
                        d.get("finding_id", ""),
                        d.get("reference_index", ""),
                        d.get("location_ok", ""),
                        d.get("category_ok", ""),
                        d.get("similarity", ""),
                        d.get("score", ""),
                        d.get("matched", ""),
                        d.get("reason", ""),
                        d.get("reference_id") or (
                            f"{d.get('sample_id', '')}#comment:{d.get('reference_index', '')}"
                        ),
                        d.get("reference_message", ""),
                        d.get("file_ok", ""),
                        d.get("line_overlap_ok", ""),
                        d.get("technical_relevance_ok", ""),
                        d.get("competent_agent_ok", ""),
                        d.get("semantic_similarity", d.get("similarity", "")),
                        d.get("final_decision", "matched" if d.get("matched") else "rejected"),
                        d.get("ambiguous", False),
                        _criteria_cell(d.get("satisfied_criteria")),
                        _criteria_cell(d.get("unsatisfied_criteria")),
                        json.dumps(d.get("evidence", {}), ensure_ascii=False, sort_keys=True),
                        d.get("justification", ""),
                    ]
                )
    return {name: str(path) for name, path in paths.items()}
