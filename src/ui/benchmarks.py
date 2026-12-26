"""Lecture en lecture seule des résultats d'évaluation persistés pour l'interface Flask.

Aucune métrique n'est recalculée ici : les valeurs affichées proviennent exclusivement des
fichiers `reports/eval/<rapport>/results.json` déjà produits par les scripts d'évaluation.
Les chemins sont confinés au dossier d'évaluation et les identifiants de rapport sont filtrés
par une liste de préfixes autorisés.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from src.ui.evaluation_presentation import (
    CATEGORY_DEFS,
    CATEGORY_ORDER,
    STATUS_TAXONOMY,
    build_presentation,
    category_for,
)

TASK_PREFIXES: dict[str, tuple[str, ...]] = {
    "cls": ("codereviewer_cls",),
    "msg": ("codereviewer_msg",),
    "ref": ("codereviewer_ref",),
    "swebench": ("swebench_",),
}
TASK_TITLES: dict[str, str] = {
    "cls": "CodeReviewer — CLS (qualité du diff)",
    "msg": "CodeReviewer — MSG (génération de commentaires)",
    "ref": "CodeReviewer — REF (raffinement de code)",
    "swebench": "SWE-bench — diagnostic, génération et résolution",
}
_SWEEBENCH_TITLES = {
    "diagnosis": "SWE-bench — diagnostic des agents (reverse / forward)",
    "resolution": "SWE-bench — génération de patchs et résolution",
    "static": "SWE-bench — validation statique et états officiels",
    "generic": "SWE-bench — rapport",
}
_REPORT_ID = re.compile(r"^[a-z0-9][a-z0-9._-]{0,79}$")
_RESULTS_FILE = "results.json"
_PLAIN_LABELS = (
    ("result", "Résultat"),
    ("meaning", "Signification"),
    ("population_evaluated", "Population évaluée"),
    ("cases_excluded", "Cas exclus"),
    ("interpretation", "Interprétation"),
    ("limitation", "Limite"),
    ("examples", "Exemples"),
)


class BenchmarkAccessError(ValueError):
    """Identifiant ou chemin de rapport refusé par la liste blanche."""


def _task_for_id(report_id: str) -> str | None:
    if not isinstance(report_id, str) or not _REPORT_ID.fullmatch(report_id):
        return None
    if ".." in report_id:
        return None
    for task, prefixes in TASK_PREFIXES.items():
        if any(report_id.startswith(prefix) for prefix in prefixes):
            return task
    return None


def resolve_report_path(eval_root: str | Path, task: str, report_id: str) -> Path:
    """Résout `results.json` uniquement dans un dossier de rapport autorisé."""
    if task not in TASK_PREFIXES:
        raise BenchmarkAccessError("Tâche d'évaluation inconnue.")
    if not isinstance(report_id, str) or not _REPORT_ID.fullmatch(report_id) or ".." in report_id:
        raise BenchmarkAccessError("Identifiant de rapport invalide.")
    prefixes = TASK_PREFIXES[task]
    if not any(report_id.startswith(prefix) for prefix in prefixes):
        raise BenchmarkAccessError("Rapport hors de la tâche demandée.")
    root = Path(eval_root).resolve()
    report_dir = (root / report_id).resolve()
    if report_dir.parent != root:
        raise BenchmarkAccessError("Rapport hors du dossier d'évaluation autorisé.")
    target = (report_dir / _RESULTS_FILE).resolve()
    if target.parent != report_dir or target.name != _RESULTS_FILE:
        raise BenchmarkAccessError("Chemin de rapport non autorisé.")
    if not target.is_file():
        raise FileNotFoundError("Résultat persisté introuvable.")
    return target


def _safe_json(path: Path) -> tuple[dict[str, Any] | None, str | None]:
    try:
        raw = path.read_text(encoding="utf-8")
        data = json.loads(raw)
    except (OSError, UnicodeError):
        return None, "Fichier de résultats illisible (erreur de lecture ou d'encodage)."
    except ValueError:
        return None, "Fichier de résultats illisible (JSON invalide ou corrompu)."
    if not isinstance(data, dict):
        return None, "Fichier de résultats invalide (objet JSON attendu)."
    return data, None


def discover_reports(
    eval_root: str | Path,
    allowed_report_ids: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Liste les rapports persistés autorisés ; un rapport corrompu est signalé, pas masqué."""
    if allowed_report_ids is not None and not allowed_report_ids:
        return []
    root = Path(eval_root)
    reports: list[dict[str, Any]] = []
    if not root.is_dir():
        return reports
    try:
        root_resolved = root.resolve()
        entries = sorted(root.iterdir(), key=lambda item: item.name)
    except OSError:
        return reports
    for entry in entries:
        if allowed_report_ids is not None and entry.name not in allowed_report_ids:
            continue
        task = _task_for_id(entry.name)
        if task is None:
            continue
        try:
            if not entry.is_dir() or entry.resolve().parent != root_resolved:
                continue
        except OSError:
            continue
        try:
            target = resolve_report_path(root_resolved, task, entry.name)
        except (BenchmarkAccessError, FileNotFoundError):
            continue
        data, error = _safe_json(target)
        meta = (
            data.get("meta")
            if isinstance(data, dict) and isinstance(data.get("meta"), dict)
            else {}
        )
        generated_at = meta.get("generated_at") or (
            data.get("generated_at") if isinstance(data, dict) else None
        )
        category_id = category_for(task, data) if isinstance(data, dict) else None
        protocol_key = (
            CATEGORY_DEFS[category_id]["protocol_key"] if category_id in CATEGORY_DEFS else None
        )
        reports.append(
            {
                "report_id": entry.name,
                "task": task,
                "kind": _swebench_kind(entry.name, data) if task == "swebench" and data else None,
                "category_id": category_id,
                "protocol_key": protocol_key,
                "status": "ok" if error is None else "error",
                "error": error,
                "generated_at": str(generated_at) if generated_at else None,
                "records": _record_count(task, data) if data else None,
                "title": _report_title(task, entry.name, data),
            }
        )
    reports.sort(key=lambda item: (item["task"], item["report_id"]))
    return reports


def _swebench_kind(report_id: str, data: dict[str, Any] | None) -> str:
    if not isinstance(data, dict):
        return "generic"
    if "generation" in data and "resolution" in data:
        return "resolution"
    if "counts" in data and "rates" in data and "instances" in data:
        return "static"
    if "instances" in data and "metrics" in data:
        return "diagnosis"
    if "diagnosis" in report_id:
        return "diagnosis"
    return "generic"


def _report_title(task: str, report_id: str, data: dict[str, Any] | None) -> str:
    if task == "swebench":
        kind = _swebench_kind(report_id, data)
        return _SWEEBENCH_TITLES.get(kind, _SWEEBENCH_TITLES["generic"])
    return TASK_TITLES.get(task, task)


def _record_count(task: str, data: dict[str, Any] | None) -> int | None:
    if not isinstance(data, dict):
        return None
    meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
    counts = meta.get("counts") if isinstance(meta.get("counts"), dict) else {}
    candidates = [
        counts.get("samples_evaluated"),
        counts.get("samples_loaded"),
        counts.get("instances_evaluated"),
        counts.get("instances_loaded"),
        counts.get("instances_requested"),
        counts.get("attempted"),
        meta.get("n_instances"),
        data.get("n_samples"),
    ]
    for value in candidates:
        if isinstance(value, int):
            return value
    if task == "msg" and isinstance(data.get("comment_level"), dict):
        value = data["comment_level"].get("n_samples")
        if isinstance(value, int):
            return value
    if isinstance(data.get("samples"), list):
        return len(data["samples"])
    if isinstance(data.get("instances"), list):
        return len(data["instances"])
    if isinstance(data.get("generation"), dict) and isinstance(
        data["generation"].get("details"), list
    ):
        return len(data["generation"]["details"])
    return None


def _fmt(value: Any, digits: int = 4) -> str:
    if value is None:
        return "Indisponible"
    if isinstance(value, bool):
        return "oui" if value else "non"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def _cell(value: Any) -> str:
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    return _fmt(value)


def _chart(
    *,
    title: str,
    definition: str,
    data_used: str,
    records: Any,
    exclusions: str,
    interpretation: str,
    rows: list[dict[str, Any]] | None = None,
    columns: list[dict[str, str]] | None = None,
    status: str = "ok",
    reason: str | None = None,
) -> dict[str, Any]:
    return {
        "title": title,
        "definition": definition,
        "data_used": data_used,
        "records": records,
        "exclusions": exclusions,
        "interpretation": interpretation,
        "rows": rows or [],
        "columns": columns or [],
        "status": status,
        "reason": reason,
    }


def _table_chart(
    *,
    title: str,
    definition: str,
    data_used: str,
    records: Any,
    exclusions: str,
    interpretation: str,
    columns: list[tuple[str, str]],
    rows: list[dict[str, Any]],
    status: str = "ok",
    reason: str | None = None,
) -> dict[str, Any]:
    return _chart(
        title=title,
        definition=definition,
        data_used=data_used,
        records=records,
        exclusions=exclusions,
        interpretation=interpretation,
        columns=[{"key": key, "label": label} for key, label in columns],
        rows=rows,
        status=status,
        reason=reason,
    )


def _exclusion_summary(counts: dict[str, Any]) -> str:
    parts: list[str] = []
    for key, label in (
        ("samples_excluded", "échantillons exclus"),
        ("excluded", "exclus"),
        ("instances_failed", "instances en échec"),
    ):
        value = counts.get(key)
        if isinstance(value, dict) and value:
            parts.append(
                f"{label} : " + ", ".join(f"{name}={count}" for name, count in value.items())
            )
        elif isinstance(value, list) and value:
            parts.append(f"{label} : {', '.join(str(item) for item in value)}")
        elif isinstance(value, int) and value:
            parts.append(f"{label} : {value}")
    for key, label in (
        ("excluded_for_agent_errors", "exclus pour erreur d'agent"),
        ("missing_label", "labels manquants"),
        ("total_not_evaluated", "non évalués"),
        ("instances_all_agents_failed", "instances avec tous agents en échec"),
        ("non_evaluable_samples", "échantillons non évaluables"),
    ):
        value = counts.get(key)
        if isinstance(value, int) and value:
            parts.append(f"{label} : {value}")
    return "; ".join(parts) if parts else "0 exclusion persistée"


def _json_key(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _plain_items(plain: Any) -> list[dict[str, str]]:
    if not isinstance(plain, dict) or not plain:
        return []
    items: list[dict[str, str]] = []
    seen: set[str] = set()
    for key, label in _PLAIN_LABELS:
        if key in plain and plain[key] is not None:
            items.append({"label": label, "value": _plain_text(plain[key])})
            seen.add(key)
    for key, value in plain.items():
        if key not in seen and value is not None:
            items.append({"label": key, "value": _plain_text(value)})
    return items


def _plain_text(value: Any) -> str:
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def _definitions(meta: dict[str, Any], data: dict[str, Any]) -> list[dict[str, str]]:
    raw = data.get("definitions")
    if not isinstance(raw, dict):
        raw = meta.get("definitions")
    if not isinstance(raw, dict):
        return []
    return [{"key": str(key), "text": _plain_text(value)} for key, value in raw.items()]


def _limitations(data: dict[str, Any], meta: dict[str, Any]) -> list[str]:
    raw = data.get("limitations")
    if not isinstance(raw, list):
        raw = meta.get("limitations")
    if not isinstance(raw, list):
        return []
    return [str(item) for item in raw]


def _bootstrap_chart(meta: dict[str, Any], records: Any, exclusions: str) -> dict[str, Any] | None:
    info = meta.get("confidence_intervals_meta")
    if not isinstance(info, dict) or not info:
        return None
    rows = [
        {"parametre": key, "valeur": _plain_text(value)}
        for key, value in info.items()
        if not isinstance(value, (dict, list))
    ]
    for key, value in info.items():
        if isinstance(value, (dict, list)):
            rows.append({"parametre": key, "valeur": _plain_text(value)})
    return _table_chart(
        title="Métadonnées des intervalles de confiance",
        definition=(
            "Paramètres de rééchantillonnage persistés avec le rapport (méthode, unité, "
            "réplications, niveau, graine)."
        ),
        data_used="meta.confidence_intervals_meta",
        records=records,
        exclusions=exclusions,
        interpretation=(
            "Ces métadonnées décrivent la procédure bootstrap ; aucun test de significativité "
            "n'est revendiqué."
        ),
        columns=[("parametre", "Paramètre"), ("valeur", "Valeur persistée")],
        rows=rows,
    )


# -- CLS -------------------------------------------------------------------------------------
def _build_cls(data: dict[str, Any], report_id: str) -> dict[str, Any]:
    meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
    metrics = data.get("metrics") if isinstance(data.get("metrics"), dict) else {}
    counts = meta.get("counts") if isinstance(meta.get("counts"), dict) else {}
    exclusions = _exclusion_summary(counts)
    n_samples = metrics.get("n_samples", data.get("n_samples"))
    charts: list[dict[str, Any]] = []
    notes: list[str] = []

    if not metrics or not isinstance(n_samples, int) or n_samples <= 0:
        charts.append(
            _chart(
                title="Matrice de confusion",
                definition="TP/FP/FN/TN entre label humain et prédiction du système.",
                data_used="metrics.confusion",
                records=n_samples if isinstance(n_samples, int) else 0,
                exclusions=exclusions,
                interpretation="Aucune matrice exploitable dans ce rapport.",
                status="empty",
                reason="Aucun échantillon évalué (n_samples absent ou nul) : rien n'est affiché.",
            )
        )
    else:
        confusion = metrics.get("confusion") or data.get("confusion") or {}
        if confusion:
            rows = [
                {"classe": label, "valeur": _fmt(confusion.get(key, 0))}
                for key, label in (
                    ("tp", "TP — positif prédit, label positif"),
                    ("fp", "FP — positif prédit, label négatif"),
                    ("fn", "FN — négatif prédit, label positif"),
                    ("tn", "TN — négatif prédit, label négatif"),
                )
            ]
            charts.append(
                _table_chart(
                    title="Matrice de confusion (classe positive = commentaire humain)",
                    definition=(
                        "Classe positive : label réel y=1 / msg non vide (hunk associé à un "
                        "commentaire de revue humain). Ce n'est pas « bug » ni « vulnérabilité »."
                    ),
                    data_used="metrics.confusion, meta.counts",
                    records=n_samples,
                    exclusions=exclusions,
                    interpretation=(
                        f"Valeurs persistées : TP={confusion.get('tp', 0)}, "
                        f"FP={confusion.get('fp', 0)}, FN={confusion.get('fn', 0)}, "
                        f"TN={confusion.get('tn', 0)} sur {n_samples} échantillons évalués."
                    ),
                    columns=[("classe", "Cellule"), ("valeur", "Valeur persistée")],
                    rows=rows,
                )
            )
        intervals = data.get("confidence_intervals")
        intervals = intervals if isinstance(intervals, dict) else {}
        keys = (
            ("accuracy", "Exactitude (accuracy)"),
            ("precision", "Précision"),
            ("recall", "Rappel"),
            ("f1", "F1"),
            ("mcc", "MCC"),
            ("balanced_accuracy", "Exactitude équilibrée"),
            ("prevalence", "Prévalence réelle"),
            ("flag_rate", "Taux d'alerte"),
        )
        rows = []
        undefined: list[str] = []
        for key, label in keys:
            value = metrics.get(key)
            if value is None:
                undefined.append(label)
                continue
            row = {"metrique": label, "valeur": _fmt(value), "ic": "Non persisté"}
            interval = intervals.get(key)
            if isinstance(interval, dict):
                row["ic"] = f"[{_fmt(interval.get('low'))} ; {_fmt(interval.get('high'))}]"
            rows.append(row)
        if rows:
            reason = None
            status = "ok"
            if undefined:
                status = "partial"
                reason = (
                    "Métrique(s) non affichée(s) car indéfinie(s) ou dénominateur nul : "
                    + ", ".join(undefined)
                    + "."
                )
            charts.append(
                _table_chart(
                    title="Métriques de classification et intervalles bootstrap persistés",
                    definition=(
                        "Métriques binaires calculées par le script CLS ; intervalles percentile "
                        "persistés lorsqu'ils sont présents. Une métrique indéfinie n'est jamais "
                        "remplacée par zéro."
                    ),
                    data_used="metrics, confidence_intervals",
                    records=n_samples,
                    exclusions=exclusions,
                    interpretation=(
                        "Lecture directe des valeurs persistées ; prudence avec le déséquilibre "
                        "des classes et la taille de l'échantillon."
                    ),
                    columns=[
                        ("metrique", "Métrique"),
                        ("valeur", "Valeur persistée"),
                        ("ic", "IC bootstrap persisté"),
                    ],
                    rows=rows,
                    status=status,
                    reason=reason,
                )
            )
        else:
            charts.append(
                _chart(
                    title="Métriques de classification",
                    definition="Métriques binaires persistées.",
                    data_used="metrics",
                    records=n_samples,
                    exclusions=exclusions,
                    interpretation="Aucune métrique définie pour cet échantillon.",
                    status="unavailable",
                    reason=(
                        "Toutes les métriques sont indéfinies (dénominateur nul) : "
                        + ", ".join(undefined)
                        if undefined
                        else "Aucune métrique persistée."
                    ),
                )
            )

        per_class = data.get("per_class") or metrics.get("per_class")
        if isinstance(per_class, dict) and per_class:
            rows = []
            for name, values in per_class.items():
                if not isinstance(values, dict):
                    continue
                rows.append(
                    {
                        "classe": name,
                        "support": _fmt(values.get("support")),
                        "precision": _fmt(values.get("precision")),
                        "rappel": _fmt(values.get("recall")),
                        "f1": _fmt(values.get("f1")),
                        "details": (
                            f"tp={_fmt(values.get('tp'))}, fn={_fmt(values.get('fn'))}, "
                            f"tn={_fmt(values.get('tn'))}, fp={_fmt(values.get('fp'))}"
                        ),
                    }
                )
            if rows:
                charts.append(
                    _table_chart(
                        title="Métriques par classe",
                        definition="Précision, rappel, F1 et support persistés pour chaque classe.",
                        data_used="per_class",
                        records=n_samples,
                        exclusions=exclusions,
                        interpretation=(
                            "Comparer les classes montre le comportement sur la classe positive et "
                            "la classe négative ; « Indisponible » signale un dénominateur nul."
                        ),
                        columns=[
                            ("classe", "Classe"),
                            ("support", "Support"),
                            ("precision", "Précision"),
                            ("rappel", "Rappel"),
                            ("f1", "F1"),
                            ("details", "TP/FN/TN/FP"),
                        ],
                        rows=rows,
                    )
                )
        else:
            charts.append(
                _chart(
                    title="Métriques par classe",
                    definition="Métriques par classe persistées.",
                    data_used="per_class",
                    records=n_samples,
                    exclusions=exclusions,
                    interpretation="Non disponibles dans ce rapport.",
                    status="partial",
                    reason=(
                        "Rapport d'ancien schéma : métriques par classe absentes ; aucune valeur "
                        "n'est recalculée côté interface."
                    ),
                )
            )

        baselines = data.get("baselines")
        rows = []
        if isinstance(baselines, dict):
            for name, values in baselines.items():
                if not isinstance(values, dict):
                    continue
                rows.append(
                    {
                        "baseline": name,
                        "prediction": _fmt(values.get("prediction")),
                        "precision": _fmt(values.get("precision")),
                        "rappel": _fmt(values.get("recall")),
                        "f1": _fmt(values.get("f1")),
                        "exactitude": _fmt(values.get("accuracy")),
                    }
                )
        elif isinstance(data.get("baseline_always_flag"), dict):
            old = data["baseline_always_flag"]
            rows.append(
                {
                    "baseline": "always_positive (ancien schéma)",
                    "prediction": "always_positive",
                    "precision": _fmt(old.get("precision")),
                    "rappel": _fmt(old.get("recall")),
                    "f1": _fmt(old.get("f1")),
                    "exactitude": "Non persistée",
                }
            )
        if rows:
            charts.append(
                _table_chart(
                    title="Baselines simples",
                    definition=(
                        "Baselines naïves persistées (toujours positif, toujours négatif, classe "
                        "majoritaire) pour situer le système."
                    ),
                    data_used="baselines / baseline_always_flag",
                    records=n_samples,
                    exclusions=exclusions,
                    interpretation=(
                        "Une baseline élevée rappelle que la classe positive est minoritaire ou "
                        "que le problème est déséquilibré ; « Indisponible » = dénominateur nul."
                    ),
                    columns=[
                        ("baseline", "Baseline"),
                        ("prediction", "Prédiction"),
                        ("precision", "Précision"),
                        ("rappel", "Rappel"),
                        ("f1", "F1"),
                        ("exactitude", "Exactitude"),
                    ],
                    rows=rows,
                    status="partial"
                    if isinstance(data.get("baseline_always_flag"), dict)
                    and not isinstance(baselines, dict)
                    else "ok",
                    reason=(
                        "Ancien schéma : seules les valeurs always_positive sont persistées."
                        if isinstance(data.get("baseline_always_flag"), dict)
                        and not isinstance(baselines, dict)
                        else None
                    ),
                )
            )
        else:
            charts.append(
                _chart(
                    title="Baselines simples",
                    definition="Baselines naïves persistées.",
                    data_used="baselines",
                    records=n_samples,
                    exclusions=exclusions,
                    interpretation="Aucune baseline persistée dans ce rapport.",
                    status="partial",
                    reason="Rapport d'ancien schéma : baselines absentes, aucun recalcul.",
                )
            )

        subgroups = data.get("subgroups")
        if isinstance(subgroups, dict) and subgroups:
            for dimension, block in subgroups.items():
                if not isinstance(block, dict):
                    continue
                groups = block.get("groups")
                if not isinstance(groups, dict):
                    continue
                rows = []
                small = 0
                for group, values in groups.items():
                    if not isinstance(values, dict):
                        continue
                    sufficient = values.get("sufficient_data")
                    if sufficient is False:
                        small += 1
                    rows.append(
                        {
                            "groupe": group,
                            "n": _fmt(values.get("n_samples")),
                            "precision": _fmt(values.get("precision")),
                            "rappel": _fmt(values.get("recall")),
                            "f1": _fmt(values.get("f1")),
                            "exactitude": _fmt(values.get("accuracy")),
                            "statut": (
                                "suffisant"
                                if sufficient
                                else "insuffisant (<10)"
                                if sufficient is False
                                else "non précisé"
                            ),
                        }
                    )
                charts.append(
                    _table_chart(
                        title=f"Sous-groupes — {dimension}",
                        definition=str(
                            block.get("definition", "Décomposition persistée par sous-groupe.")
                        ),
                        data_used=f"subgroups.{dimension}.groups",
                        records=n_samples,
                        exclusions=exclusions,
                        interpretation=(
                            f"{len(rows)} groupe(s) persisté(s), dont {small} avec données "
                            "insuffisantes : ces sous-groupes sont indicatifs, sans conclusion "
                            "statistique."
                        ),
                        columns=[
                            ("groupe", "Groupe"),
                            ("n", "n"),
                            ("precision", "Précision"),
                            ("rappel", "Rappel"),
                            ("f1", "F1"),
                            ("exactitude", "Exactitude"),
                            ("statut", "Statut"),
                        ],
                        rows=rows,
                        status="partial" if small else "ok",
                        reason=(
                            "Données insuffisantes pour certains sous-groupes : pas d'inférence."
                            if small
                            else None
                        ),
                    )
                )
        else:
            charts.append(
                _chart(
                    title="Sous-groupes",
                    definition="Décomposition par langage, reconstruction ou projet.",
                    data_used="subgroups",
                    records=n_samples,
                    exclusions=exclusions,
                    interpretation="Non disponibles dans ce rapport.",
                    status="partial",
                    reason="Rapport d'ancien schéma : sous-groupes absents.",
                )
            )

        ablations = data.get("ablations")
        if isinstance(ablations, dict) and ablations.get("executed"):
            results = ablations.get("results")
            rows = []
            if isinstance(results, dict):
                for removed, values in results.items():
                    if not isinstance(values, dict):
                        continue
                    ab_metrics = (
                        values.get("metrics") if isinstance(values.get("metrics"), dict) else {}
                    )
                    conf = ab_metrics.get("confusion") or values.get("confusion") or {}
                    conditions = values.get("execution_conditions")
                    conditions = conditions if isinstance(conditions, dict) else {}
                    rows.append(
                        {
                            "retire": removed,
                            "actifs": ", ".join(values.get("active_agents", []) or []),
                            "tp": _fmt(conf.get("tp", 0)),
                            "fp": _fmt(conf.get("fp", 0)),
                            "fn": _fmt(conf.get("fn", 0)),
                            "precision": _fmt(ab_metrics.get("precision")),
                            "rappel": _fmt(ab_metrics.get("recall")),
                            "f1": _fmt(ab_metrics.get("f1")),
                            "llm": _fmt(conditions.get("llm_calls")),
                            "duree_s": _fmt(values.get("elapsed_seconds")),
                            "execute": _fmt(values.get("executed")),
                        }
                    )
            method = str(ablations.get("method", "ablation persistée"))
            conditions = ablations.get("conditions")
            conditions = conditions if isinstance(conditions, dict) else {}
            note = conditions.get("budget_difference") or conditions.get("note") or ""
            charts.append(
                _table_chart(
                    title="Ablations individuelles des agents",
                    definition=f"Méthode persistée : {method}",
                    data_used="ablations.results",
                    records=n_samples,
                    exclusions=exclusions,
                    interpretation=(
                        "Chaque ligne retire un agent et relance réellement le workflow ; "
                        "« Indisponible » pour F1 signifie qu'aucun positif n'est prédit. "
                        + (f"Budget : {note}" if note else "")
                    ),
                    columns=[
                        ("retire", "Agent retiré"),
                        ("actifs", "Agents actifs"),
                        ("tp", "TP"),
                        ("fp", "FP"),
                        ("fn", "FN"),
                        ("precision", "Précision"),
                        ("rappel", "Rappel"),
                        ("f1", "F1"),
                        ("llm", "Appels LLM"),
                        ("duree_s", "Durée (s)"),
                        ("execute", "Exécutée"),
                    ],
                    rows=rows,
                )
            )
        else:
            charts.append(
                _chart(
                    title="Ablations individuelles des agents",
                    definition="Workflow relancé sans chaque agent.",
                    data_used="ablations",
                    records=n_samples,
                    exclusions=exclusions,
                    interpretation="Aucune ablation exécutée dans ce rapport.",
                    status="partial",
                    reason="Ablations non exécutées : aucune valeur n'est simulée.",
                )
            )

    bootstrap = _bootstrap_chart(meta, n_samples, exclusions)
    if bootstrap:
        charts.append(bootstrap)

    samples_raw = [s for s in data.get("samples", []) if isinstance(s, dict)]
    summaries = []
    for index, sample in enumerate(samples_raw):
        summaries.append(
            {
                "index": index,
                "sample_id": _fmt(sample.get("sample_id")),
                "evaluated": _fmt(sample.get("evaluated")),
                "label": _fmt(sample.get("label")),
                "flagged": _fmt(sample.get("flagged")),
                "n_findings": _fmt(sample.get("n_findings")),
                "max_severity": _fmt(sample.get("max_severity")),
                "language": _fmt(sample.get("language")),
                "project": _fmt(sample.get("project")),
                "approx": _fmt(sample.get("approximate_reconstruction")),
            }
        )
    sample_columns = [
        ("sample_id", "sample_id"),
        ("evaluated", "Évalué"),
        ("label", "Label réel"),
        ("flagged", "Prédit positif"),
        ("n_findings", "Constats"),
        ("max_severity", "Gravité max"),
        ("language", "Langage"),
        ("project", "Projet"),
        ("approx", "Reconstruction approx."),
    ]
    return {
        "report_id": report_id,
        "title": TASK_TITLES["cls"],
        "charts": charts,
        "samples": summaries,
        "sample_columns": sample_columns,
        "sample_kind": "échantillon",
        "raw_samples": samples_raw,
        "notes": notes,
        "summary_values": [
            ("Échantillons évalués", _fmt(n_samples)),
            ("F1 persisté", _fmt(metrics.get("f1"))),
            ("Exactitude persistée", _fmt(metrics.get("accuracy"))),
            ("Rappel persisté", _fmt(metrics.get("recall"))),
            ("Précision persistée", _fmt(metrics.get("precision"))),
        ],
    }


# -- MSG -------------------------------------------------------------------------------------
def _build_msg(data: dict[str, Any], report_id: str) -> dict[str, Any]:
    meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
    counts = meta.get("counts") if isinstance(meta.get("counts"), dict) else {}
    comment = data.get("comment_level") if isinstance(data.get("comment_level"), dict) else {}
    exclusions = _exclusion_summary(counts)
    n_samples = comment.get("n_samples", meta.get("counts", {}).get("samples_loaded"))
    charts: list[dict[str, Any]] = []
    notes: list[str] = []

    if not comment or not isinstance(n_samples, int) or n_samples <= 0:
        charts.append(
            _chart(
                title="Matching au niveau commentaire",
                definition="Appariement constats ↔ commentaires de référence.",
                data_used="comment_level",
                records=0,
                exclusions=exclusions,
                interpretation="Aucune évaluation MSG exploitable.",
                status="empty",
                reason="Aucun échantillon évalué ou bloc comment_level absent.",
            )
        )
        return _finish_msg(data, meta, report_id, charts, [], notes, exclusions, n_samples)

    overall = comment.get("overall") if isinstance(comment.get("overall"), dict) else {}
    rows = [
        {
            "indicateur": "Commentaires de référence",
            "valeur": _fmt(comment.get("n_reference_comments")),
            "definition": "Nombre total de commentaires humains examinés.",
        },
        {
            "indicateur": "Constats prédits",
            "valeur": _fmt(comment.get("n_predicted_findings")),
            "definition": "Constats actifs produits par les agents.",
        },
        {
            "indicateur": "Paires appariées",
            "valeur": _fmt(comment.get("n_matched_pairs")),
            "definition": "Associations retenues après affectation.",
        },
        {
            "indicateur": "Rappel — toutes références",
            "valeur": _fmt(comment.get("recall_all_references")),
            "definition": "Références appariées / toutes les références (adressables ou non).",
        },
        {
            "indicateur": "Rappel — références adressables",
            "valeur": _fmt(comment.get("recall_addressable_references")),
            "definition": "Références relevant des compétences des agents.",
        },
        {
            "indicateur": "Références adressables",
            "valeur": _fmt(comment.get("n_addressable_references")),
            "definition": "Références jugées adressables (classification persistée).",
        },
        {
            "indicateur": "Références non adressables",
            "valeur": _fmt(comment.get("n_non_addressable_references")),
            "definition": "Références hors compétences des agents (jamais attribuées).",
        },
        {
            "indicateur": "Précision (borne inférieure)",
            "valeur": _fmt(comment.get("precision_lower_bound")),
            "definition": "Constats appariés / constats prédits ; borne basse.",
        },
        {
            "indicateur": "Vrais positifs / Faux positifs / Faux négatifs",
            "valeur": (
                f"{_fmt(overall.get('tp'))} / {_fmt(overall.get('fp'))} / {_fmt(overall.get('fn'))}"
            ),
            "definition": "Décompte persisté (faux positifs = borne inférieure).",
        },
    ]
    charts.append(
        _table_chart(
            title="Rappel et précision au niveau commentaire",
            definition=(
                "Un appariement relie un constat à un commentaire de référence selon des "
                "critères explicites (fichier, lignes, catégorie, similarité, pertinence, "
                "agent compétent). La précision est une borne inférieure."
            ),
            data_used="comment_level.*",
            records=n_samples,
            exclusions=exclusions,
            interpretation=(
                f"Rappel global persisté = {_fmt(comment.get('recall_all_references'))} ; "
                f"rappel adressable = {_fmt(comment.get('recall_addressable_references'))} ; "
                f"précision borne basse = {_fmt(comment.get('precision_lower_bound'))}. "
                "Les références non adressables ne sont jamais inventées ni attribuées."
            ),
            columns=[
                ("indicateur", "Indicateur"),
                ("valeur", "Valeur persistée"),
                ("definition", "Définition"),
            ],
            rows=rows,
        )
    )

    per_category = comment.get("per_category")
    if isinstance(per_category, dict) and per_category:
        rows = []
        for category, values in per_category.items():
            if not isinstance(values, dict):
                continue
            rows.append(
                {
                    "categorie": category,
                    "references": _fmt(values.get("references")),
                    "matched": _fmt(values.get("matched_references")),
                    "constats": _fmt(values.get("findings")),
                    "constats_matches": _fmt(values.get("matched_findings")),
                    "rappel": _fmt(values.get("recall")),
                    "precision": _fmt(values.get("precision_lower_bound")),
                }
            )
        charts.append(
            _table_chart(
                title="Matching par catégorie de commentaire",
                definition=(
                    "Décomposition persistée par catégorie inférée des commentaires de référence."
                ),
                data_used="comment_level.per_category",
                records=n_samples,
                exclusions=exclusions,
                interpretation=(
                    "« Indisponible » signale un dénominateur nul ; la catégorie des "
                    "commentaires est inférée par règles lexicales."
                ),
                columns=[
                    ("categorie", "Catégorie"),
                    ("references", "Références"),
                    ("matched", "Réf. appariées"),
                    ("constats", "Constats"),
                    ("constats_matches", "Constats appariés"),
                    ("rappel", "Rappel"),
                    ("precision", "Précision borne basse"),
                ],
                rows=rows,
            )
        )

    diagnostics = data.get("matching_diagnostics")
    if isinstance(diagnostics, dict) and isinstance(diagnostics.get("global"), dict):
        diag = diagnostics["global"]
        rows = [
            {"indicateur": key, "valeur": _fmt(diag.get(key))}
            for key in (
                "association_records",
                "candidate_pairs",
                "matched_pairs",
                "ambiguous_pairs",
                "rejected_pairs",
            )
        ]
        for reason, count in sorted((diag.get("reason_counts") or {}).items()):
            rows.append({"indicateur": f"motif de rejet — {reason}", "valeur": _fmt(count)})
        for criterion, count in sorted((diag.get("criteria_unsatisfied_counts") or {}).items()):
            rows.append(
                {"indicateur": f"critère non satisfait — {criterion}", "valeur": _fmt(count)}
            )
        for decision, count in sorted((diag.get("final_decision_counts") or {}).items()):
            rows.append({"indicateur": f"décision finale — {decision}", "valeur": _fmt(count)})
        config = meta.get("match_config") or {}
        strategy = meta.get("matching_strategy") or {}
        thresholds = meta.get("thresholds_defined_before_evaluation")
        charts.append(
            _table_chart(
                title="Diagnostic du matching (critères et décisions)",
                definition=(
                    "Correspondance persistée entre paires constat × commentaire : "
                    + _plain_text(strategy.get("criteria", "critères non documentés"))
                    + ". Seuils : "
                    + _plain_text(config)
                ),
                data_used="matching_diagnostics.global, meta.match_config",
                records=n_samples,
                exclusions=exclusions,
                interpretation=(
                    f"{_fmt(diag.get('association_records'))} association(s) examinée(s), "
                    f"{_fmt(diag.get('matched_pairs'))} retenue(s), "
                    f"{_fmt(diag.get('ambiguous_pairs'))} ambiguë(s). "
                    + (
                        "Seuils déclarés définis avant l'évaluation."
                        if thresholds
                        else "Antériorité des seuils non documentée dans ce rapport."
                    )
                ),
                columns=[("indicateur", "Indicateur"), ("valeur", "Valeur persistée")],
                rows=rows,
                status="ok" if thresholds else "partial",
                reason=None if thresholds else "Rapport sans horodatage d'antériorité des seuils.",
            )
        )
    else:
        charts.append(
            _chart(
                title="Diagnostic du matching (critères et décisions)",
                definition="Décisions d'appariement persistées par paire.",
                data_used="matching_diagnostics",
                records=n_samples,
                exclusions=exclusions,
                interpretation="Diagnostic détaillé absent de ce rapport.",
                status="partial",
                reason=(
                    "Ancien schéma : décisions par paire non agrégées ; consulter les "
                    "échantillons ou relancer l'évaluation."
                ),
            )
        )

    by_agent = data.get("comment_level_by_agent")
    if isinstance(by_agent, dict) and by_agent:
        rows = []
        for agent, values in by_agent.items():
            if not isinstance(values, dict):
                continue
            rows.append(
                {
                    "agent": agent,
                    "constats": _fmt(values.get("n_findings")),
                    "references": _fmt(values.get("n_reference_comments")),
                    "adressables": _fmt(values.get("n_addressable_references")),
                    "rappel": _fmt(values.get("recall_all_references")),
                    "rappel_adressable": _fmt(values.get("recall_addressable_references")),
                    "precision": _fmt(values.get("precision_lower_bound")),
                    "tp": _fmt(values.get("tp")),
                    "fp": _fmt(values.get("fp")),
                    "fn": _fmt(values.get("fn")),
                    "fn_adressables": _fmt(values.get("addressable_false_negatives")),
                    "ambigus": _fmt(values.get("ambiguous_pairs")),
                    "non_evaluable": _fmt(values.get("non_evaluable_samples_for_agent")),
                }
            )
        charts.append(
            _table_chart(
                title="Statistiques persistées par agent",
                definition=(
                    "Matching relancé sur les seuls constats de chaque agent ; chaque ligne "
                    "provient du rapport persisté, sans attribution inventée référence→agent."
                ),
                data_used="comment_level_by_agent",
                records=n_samples,
                exclusions=exclusions,
                interpretation=(
                    "Comparaison descriptive par agent ; les références non adressables et "
                    "les faux négatifs adressables sont distingués."
                ),
                columns=[
                    ("agent", "Agent"),
                    ("constats", "Constats"),
                    ("references", "Références"),
                    ("adressables", "Réf. adressables"),
                    ("rappel", "Rappel global"),
                    ("rappel_adressable", "Rappel adressable"),
                    ("precision", "Précision borne basse"),
                    ("tp", "TP"),
                    ("fp", "FP"),
                    ("fn", "FN"),
                    ("fn_adressables", "FN adressables"),
                    ("ambigus", "Paires ambiguës"),
                    ("non_evaluable", "Non évaluable"),
                ],
                rows=rows,
            )
        )
    else:
        charts.append(
            _chart(
                title="Statistiques persistées par agent",
                definition="Métriques par agent.",
                data_used="comment_level_by_agent",
                records=n_samples,
                exclusions=exclusions,
                interpretation="Statistiques par agent absentes.",
                status="partial",
                reason="Aucune statistique par agent persistée dans ce rapport.",
            )
        )

    quality = data.get("quality_estimation")
    if isinstance(quality, dict) and quality:
        charts.append(
            _table_chart(
                title="Estimation qualité (diff) persistée",
                definition="Estimation qualité persistée pour la tâche MSG.",
                data_used="quality_estimation",
                records=n_samples,
                exclusions=exclusions,
                interpretation="Valeurs persistées telles quelles.",
                columns=[("indicateur", "Indicateur"), ("valeur", "Valeur persistée")],
                rows=[{"indicateur": str(k), "valeur": _cell(v)} for k, v in quality.items()],
            )
        )

    bootstrap = _bootstrap_chart(meta, n_samples, exclusions)
    if bootstrap:
        charts.append(bootstrap)

    samples_raw = [s for s in data.get("samples", []) if isinstance(s, dict)]
    summaries = []
    for index, sample in enumerate(samples_raw):
        decisions = sample.get("decisions") if isinstance(sample.get("decisions"), list) else []
        decision_summary = sample.get("decision_summary")
        final_counts = (
            decision_summary.get("final_decision_counts")
            if isinstance(decision_summary, dict)
            else None
        )
        summaries.append(
            {
                "index": index,
                "sample_id": _fmt(sample.get("sample_id")),
                "language": _fmt(sample.get("language")),
                "project": _fmt(sample.get("project")),
                "references": _fmt(len(sample.get("references") or [])),
                "constats": _fmt(len(sample.get("findings") or [])),
                "matchees": _fmt(len(sample.get("matches") or [])),
                "associations": _fmt(len(decisions)),
                "decisions": _plain_text(final_counts) if final_counts else "—",
                "approx": _fmt(sample.get("approximate_reconstruction")),
            }
        )
    sample_columns = [
        ("sample_id", "sample_id"),
        ("language", "Langage"),
        ("project", "Projet"),
        ("references", "Références"),
        ("constats", "Constats"),
        ("matchees", "Paires appariées"),
        ("associations", "Associations examinées"),
        ("decisions", "Décisions finales persistées"),
        ("approx", "Reconstruction approx."),
    ]
    result = _finish_msg(data, meta, report_id, charts, summaries, notes, exclusions, n_samples)
    result["sample_columns"] = sample_columns
    result["raw_samples"] = samples_raw
    return result


def _finish_msg(
    data: dict[str, Any],
    meta: dict[str, Any],
    report_id: str,
    charts: list[dict[str, Any]],
    summaries: list[dict[str, Any]],
    notes: list[str],
    exclusions: str,
    n_samples: Any,
) -> dict[str, Any]:
    comment = data.get("comment_level") if isinstance(data.get("comment_level"), dict) else {}
    return {
        "report_id": report_id,
        "title": TASK_TITLES["msg"],
        "charts": charts,
        "samples": summaries,
        "sample_columns": [],
        "sample_kind": "échantillon",
        "raw_samples": [],
        "notes": notes,
        "summary_values": [
            ("Échantillons évalués", _fmt(n_samples)),
            (
                "Rappel global persisté",
                _fmt(comment.get("recall_all_references")),
            ),
            (
                "Rappel adressable persisté",
                _fmt(comment.get("recall_addressable_references")),
            ),
            ("Constats prédits", _fmt(comment.get("n_predicted_findings"))),
            ("Paires appariées", _fmt(comment.get("n_matched_pairs"))),
        ],
    }


# -- REF -------------------------------------------------------------------------------------
def _build_ref(data: dict[str, Any], report_id: str) -> dict[str, Any]:
    meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
    metrics = data.get("metrics") if isinstance(data.get("metrics"), dict) else {}
    counts = meta.get("counts") if isinstance(meta.get("counts"), dict) else {}
    exclusions = _exclusion_summary(counts)
    attempted = metrics.get("attempted", counts.get("attempted"))
    charts: list[dict[str, Any]] = []

    if not metrics or not isinstance(attempted, int) or attempted <= 0:
        charts.append(
            _chart(
                title="Tentatives de raffinement",
                definition="Tentatives de raffinement de code exécutées.",
                data_used="metrics",
                records=attempted if isinstance(attempted, int) else 0,
                exclusions=exclusions,
                interpretation="Aucune tentative exploitable dans ce rapport.",
                status="empty",
                reason="Aucune tentative persistée (attempted absent ou nul).",
            )
        )
    else:
        statuses = counts.get("statuses")
        if isinstance(statuses, dict) and statuses:
            rows = [{"statut": status, "valeur": _fmt(value)} for status, value in statuses.items()]
            charts.append(
                _table_chart(
                    title="Répartition des statuts de raffinement",
                    definition=(
                        "Statuts persistés : ok (édition valide non vide), no_change, "
                        "parse_error, invalid_edit, syntax_error, llm_error, budget_exhausted, "
                        "engine_error."
                    ),
                    data_used="meta.counts.statuses",
                    records=attempted,
                    exclusions=exclusions,
                    interpretation=(
                        "Comptes persistés par statut ; un statut absent du rapport n'est pas "
                        "supposé nul."
                    ),
                    columns=[("statut", "Statut"), ("valeur", "Nombre persisté")],
                    rows=rows,
                )
            )

        rows = []
        undefined = []
        for key, label in (
            ("valid_refinement_rate", "Taux de raffinements valides"),
            ("no_change_rate", "Taux de no_change"),
            ("syntax_valid_rate", "Taux de syntaxe valide"),
            ("llm_error_rate", "Taux d'erreur LLM"),
            ("budget_exhausted_rate", "Taux de budget épuisé"),
            ("parse_error_rate", "Taux de parse_error"),
            ("invalid_edit_rate", "Taux de invalid_edit"),
            ("syntax_error_rate", "Taux de syntax_error"),
            ("engine_error_rate", "Taux de engine_error"),
        ):
            value = metrics.get(key)
            if value is None:
                undefined.append(label)
                continue
            rows.append({"indicateur": label, "valeur": _fmt(value)})
        rows.append({"indicateur": "Tentatives", "valeur": _fmt(attempted)})
        if "valid_refinements" in metrics:
            rows.append(
                {"indicateur": "Raffinements valides", "valeur": _fmt(metrics["valid_refinements"])}
            )
        charts.append(
            _table_chart(
                title="Taux persistés du moteur de raffinement",
                definition=(
                    "Taux calculés par le script REF à partir des tentatives ; un raffinement "
                    "valide (status ok, diff non vide) n'est pas une correction fonctionnelle."
                ),
                data_used="metrics",
                records=attempted,
                exclusions=exclusions,
                interpretation=(
                    f"Valeurs persistées (mode {_fmt(meta.get('mode'))}). "
                    "Aucun test fonctionnel n'est exécuté par cette évaluation."
                ),
                columns=[("indicateur", "Indicateur"), ("valeur", "Valeur persistée")],
                rows=rows,
                status="partial" if undefined else "ok",
                reason=(
                    "Taux non affiché(s) car indéfini(s) : " + ", ".join(undefined)
                    if undefined
                    else None
                ),
            )
        )

        comparison = data.get("reference_comparison")
        if isinstance(comparison, dict) and comparison:
            rows = [
                {"indicateur": key, "valeur": _cell(value)} for key, value in comparison.items()
            ]
            charts.append(
                _table_chart(
                    title="Comparaison indicative à la correction de référence",
                    definition=(
                        "Similarité textuelle et recouvrement de lignes modifiées avec la "
                        "référence ; indicatif, jamais une preuve de correction fonctionnelle."
                    ),
                    data_used="reference_comparison",
                    records=attempted,
                    exclusions=exclusions,
                    interpretation=(
                        "Une similarité élevée ne prouve pas la correction ; une similarité "
                        "faible ne prouve pas l'erreur (plusieurs solutions possibles)."
                    ),
                    columns=[("indicateur", "Indicateur"), ("valeur", "Valeur persistée")],
                    rows=rows,
                )
            )
        else:
            charts.append(
                _chart(
                    title="Comparaison indicative à la correction de référence",
                    definition="Comparaison textuelle avec la correction de référence.",
                    data_used="reference_comparison",
                    records=attempted,
                    exclusions=exclusions,
                    interpretation="Comparaison absente du rapport persisté.",
                    status="partial",
                    reason="Aucune comparaison de référence persistée ; lecture partielle.",
                )
            )

        charts.append(
            _chart(
                title="Tests fonctionnels",
                definition="Exécution des tests du programme après raffinement.",
                data_used="aucune donnée persistée",
                records=attempted,
                exclusions=exclusions,
                interpretation=(
                    "La validité syntaxique et la similarité à la référence sont présentées "
                    "séparément ; elles ne remplacent pas des tests fonctionnels."
                ),
                status="unavailable",
                reason=(
                    "Aucun test fonctionnel exécuté : la correction fonctionnelle n'est pas "
                    "validée par cette évaluation."
                ),
            )
        )

        dimensions = data.get("evaluation_dimensions")
        if isinstance(dimensions, dict) and dimensions:
            rows = [
                {"dimension": str(key), "valeur": _cell(value)} for key, value in dimensions.items()
            ]
            charts.append(
                _table_chart(
                    title="Dimensions d'évaluation séparées",
                    definition=(
                        "Séparation persistée entre validité syntaxique, similarité de référence, "
                        "tests fonctionnels et isolation génération/évaluation."
                    ),
                    data_used="evaluation_dimensions",
                    records=attempted,
                    exclusions=exclusions,
                    interpretation=(
                        "Chaque dimension est interprétée séparément ; aucune synthèse "
                        "fonctionnelle n'en est déduite."
                    ),
                    columns=[("dimension", "Dimension"), ("valeur", "Valeur persistée")],
                    rows=rows,
                )
            )
        else:
            charts.append(
                _chart(
                    title="Dimensions d'évaluation séparées",
                    definition="Séparation syntaxe / référence / fonctionnel / isolation.",
                    data_used="evaluation_dimensions",
                    records=attempted,
                    exclusions=exclusions,
                    interpretation="Non disponibles dans ce rapport.",
                    status="partial",
                    reason="Rapport d'ancien schéma : dimensions absentes, aucun recalcul.",
                )
            )

        bootstrap = _bootstrap_chart(meta, attempted, exclusions)
        if bootstrap:
            charts.append(bootstrap)

    samples_raw = [s for s in data.get("samples", []) if isinstance(s, dict)]
    summaries = []
    for index, sample in enumerate(samples_raw):
        summaries.append(
            {
                "index": index,
                "sample_id": _fmt(sample.get("sample_id")),
                "status": _fmt(sample.get("status")),
                "valid": _fmt(sample.get("valid_refinement")),
                "syntax_checked": _fmt(sample.get("syntax_checked")),
                "final_syntax_valid": _fmt(sample.get("final_syntax_valid")),
                "llm_calls": _fmt(sample.get("llm_calls")),
                "exact_match": _fmt(sample.get("exact_match")),
                "line_similarity": _fmt(sample.get("line_similarity")),
                "changed_lines_overlap": _fmt(sample.get("changed_lines_overlap")),
            }
        )
    sample_columns = [
        ("sample_id", "sample_id"),
        ("status", "Statut"),
        ("valid", "Raffinement valide"),
        ("syntax_checked", "Syntaxe contrôlée"),
        ("final_syntax_valid", "Syntaxe finale valide"),
        ("llm_calls", "Appels LLM"),
        ("exact_match", "Exact match"),
        ("line_similarity", "Similarité lignes"),
        ("changed_lines_overlap", "Recouvrement modifié"),
    ]
    return {
        "report_id": report_id,
        "title": TASK_TITLES["ref"],
        "charts": charts,
        "samples": summaries,
        "sample_columns": sample_columns,
        "sample_kind": "échantillon",
        "raw_samples": samples_raw,
        "notes": [],
        "summary_values": [
            ("Tentatives", _fmt(attempted)),
            ("Raffinements valides persistés", _fmt(metrics.get("valid_refinements"))),
            ("Taux valide persisté", _fmt(metrics.get("valid_refinement_rate"))),
            ("Taux syntaxe valide persisté", _fmt(metrics.get("syntax_valid_rate"))),
            ("Mode", _fmt(meta.get("mode"))),
        ],
    }


# -- SWE-bench -------------------------------------------------------------------------------
def _build_swebench(data: dict[str, Any], report_id: str) -> dict[str, Any]:
    kind = _swebench_kind(report_id, data)
    if kind == "diagnosis":
        return _build_swebench_diagnosis(data, report_id)
    if kind == "resolution":
        return _build_swebench_resolution(data, report_id)
    if kind == "static":
        return _build_swebench_static(data, report_id)
    meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
    counts = meta.get("counts") if isinstance(meta.get("counts"), dict) else {}
    exclusions = _exclusion_summary(counts)
    charts = [
        _chart(
            title="Synthèse du rapport SWE-bench",
            definition="Schéma de rapport non reconnu.",
            data_used="meta",
            records=_record_count("swebench", data),
            exclusions=exclusions,
            interpretation="Lecture partielle : aucune métrique n'est interprétée.",
            status="unavailable",
            reason="Rapport présent mais schéma non reconnu ; consulter le fichier persisté.",
        )
    ]
    return {
        "report_id": report_id,
        "title": _SWEEBENCH_TITLES["generic"],
        "charts": charts,
        "samples": [],
        "sample_columns": [],
        "sample_kind": "instance",
        "raw_samples": [],
        "notes": [],
        "summary_values": [("Statut de lecture", "Partiel — schéma non reconnu")],
        "validation_instances": {},
    }


def _build_swebench_diagnosis(data: dict[str, Any], report_id: str) -> dict[str, Any]:
    meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
    metrics = data.get("metrics") if isinstance(data.get("metrics"), dict) else {}
    counts = meta.get("counts") if isinstance(meta.get("counts"), dict) else {}
    exclusions = _exclusion_summary(counts)
    n_instances = counts.get("instances_evaluated", counts.get("instances_requested"))
    charts: list[dict[str, Any]] = []

    if not metrics or not isinstance(n_instances, int) or n_instances <= 0:
        charts.append(
            _chart(
                title="Diagnostic reverse / forward",
                definition="Détection de régression architecturale sur patchs inversés.",
                data_used="metrics",
                records=n_instances if isinstance(n_instances, int) else 0,
                exclusions=exclusions,
                interpretation="Aucune instance évaluée de façon exploitable.",
                status="empty",
                reason="Aucune instance évaluée ou métriques absentes.",
            )
        )
    else:
        labels = (
            ("reverse_flag_rate", "Taux d'alerte scénario reverse (régression réelle)"),
            ("forward_false_alarm_rate", "Taux de fausse alerte scénario forward"),
            ("discrimination_youden_j", "Indice de discrimination de Youden J"),
            ("reverse_localization_rate", "Taux de localisation reverse"),
            ("reverse_patch_file_hit_rate", "Taux de fichiers du patch touchés (reverse)"),
        )
        rows = [
            {"indicateur": label, "valeur": _fmt(metrics.get(key))}
            for key, label in labels
            if metrics.get(key) is not None
        ]
        intervals = data.get("confidence_intervals")
        intervals = intervals if isinstance(intervals, dict) else {}
        charts.append(
            _table_chart(
                title="Détection de régression (reverse) et fausses alertes (forward)",
                definition=(
                    "Reverse : le correctif de référence inversé est traité comme une PR "
                    "défaillante (les tests FAIL_TO_PASS échouent). Forward : code corrigé traité "
                    "comme une PR à relire. Mesure la détection de régression, pas la résolution."
                ),
                data_used="metrics, meta.counts",
                records=n_instances,
                exclusions=exclusions,
                interpretation=(
                    f"{n_instances} instance(s) évaluée(s) ; taux reverse persisté = "
                    f"{_fmt(metrics.get('reverse_flag_rate'))}, fausses alertes forward = "
                    f"{_fmt(metrics.get('forward_false_alarm_rate'))}. "
                    "Les agents statiques couvrent surtout des régressions structurelles."
                ),
                columns=[("indicateur", "Indicateur"), ("valeur", "Valeur persistée")],
                rows=rows,
            )
        )
        baseline = metrics.get("baseline_always_flag")
        if isinstance(baseline, dict) and baseline:
            charts.append(
                _table_chart(
                    title="Baseline « toujours alerter »",
                    definition="Baseline naïve qui signale systématiquement une régression.",
                    data_used="metrics.baseline_always_flag",
                    records=n_instances,
                    exclusions=exclusions,
                    interpretation=(
                        "Sert de repère : un taux d'alerte élevé sans spécificité n'est pas "
                        "une performance de détection."
                    ),
                    columns=[("indicateur", "Indicateur"), ("valeur", "Valeur persistée")],
                    rows=[{"indicateur": str(k), "valeur": _cell(v)} for k, v in baseline.items()],
                )
            )
        if intervals:
            rows = []
            for key, interval in intervals.items():
                if not isinstance(interval, dict):
                    continue
                rows.append(
                    {
                        "indicateur": key,
                        "bas": _fmt(interval.get("low")),
                        "haut": _fmt(interval.get("high")),
                    }
                )
            if rows:
                charts.append(
                    _table_chart(
                        title="Intervalles bootstrap persistés",
                        definition="Bornes basses et hautes persistées pour les taux.",
                        data_used="confidence_intervals",
                        records=n_instances,
                        exclusions=exclusions,
                        interpretation=(
                            "Intervalles très larges possibles sur petit échantillon ; aucune "
                            "conclusion de significativité n'est tirée."
                        ),
                        columns=[
                            ("indicateur", "Indicateur"),
                            ("bas", "Borne basse"),
                            ("haut", "Borne haute"),
                        ],
                        rows=rows,
                    )
                )
        bootstrap = _bootstrap_chart(meta, n_instances, exclusions)
        if bootstrap:
            charts.append(bootstrap)

    instances_raw = [i for i in data.get("instances", []) if isinstance(i, dict)]
    summaries = []
    for index, inst in enumerate(instances_raw):
        scenarios = inst.get("scenarios") if isinstance(inst.get("scenarios"), dict) else {}
        reverse = scenarios.get("reverse") if isinstance(scenarios.get("reverse"), dict) else {}
        forward = scenarios.get("forward") if isinstance(scenarios.get("forward"), dict) else {}
        summaries.append(
            {
                "index": index,
                "instance_id": _fmt(inst.get("instance_id")),
                "repo": _fmt(inst.get("repo")),
                "reverse_flag": _fmt(reverse.get("flagged")),
                "reverse_findings": _fmt(reverse.get("n_active_findings")),
                "forward_flag": _fmt(forward.get("flagged")),
                "forward_findings": _fmt(forward.get("n_active_findings")),
            }
        )
    return {
        "report_id": report_id,
        "title": _SWEEBENCH_TITLES["diagnosis"],
        "charts": charts,
        "samples": summaries,
        "sample_columns": [
            ("instance_id", "instance_id"),
            ("repo", "Dépôt"),
            ("reverse_flag", "Reverse : alerte"),
            ("reverse_findings", "Reverse : constats"),
            ("forward_flag", "Forward : alerte"),
            ("forward_findings", "Forward : constats"),
        ],
        "sample_kind": "instance",
        "raw_samples": instances_raw,
        "notes": [],
        "summary_values": [
            ("Instances évaluées", _fmt(n_instances)),
            ("Taux d'alerte reverse", _fmt(metrics.get("reverse_flag_rate"))),
            ("Fausses alertes forward", _fmt(metrics.get("forward_false_alarm_rate"))),
            ("Youden J", _fmt(metrics.get("discrimination_youden_j"))),
        ],
        "validation_instances": {},
    }


def _build_swebench_resolution(data: dict[str, Any], report_id: str) -> dict[str, Any]:
    meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
    generation = data.get("generation") if isinstance(data.get("generation"), dict) else {}
    resolution = data.get("resolution") if isinstance(data.get("resolution"), dict) else {}
    n_instances = generation.get("n_instances", len(generation.get("details") or []))
    exclusions = "0 exclusion persistée"
    charts: list[dict[str, Any]] = []
    status_counts = generation.get("status_counts")
    if isinstance(status_counts, dict) and status_counts:
        charts.append(
            _table_chart(
                title="Statuts de génération de patchs",
                definition=(
                    "Statuts persistés du PatchGenerator (composant indépendant, distinct des "
                    "quatre agents de revue) : ok, empty, llm_error, etc."
                ),
                data_used="generation.status_counts",
                records=n_instances,
                exclusions=exclusions,
                interpretation=(
                    f"{_fmt(n_instances)} instance(s), taux de patch valide persisté = "
                    f"{_fmt(generation.get('valid_patch_rate'))}, "
                    f"{_fmt(generation.get('llm_calls'))} appel(s) LLM. "
                    "Un patch généré n'est pas une résolution."
                ),
                columns=[("statut", "Statut"), ("valeur", "Nombre persisté")],
                rows=[
                    {"statut": key, "valeur": _fmt(value)} for key, value in status_counts.items()
                ],
            )
        )
    else:
        charts.append(
            _chart(
                title="Statuts de génération de patchs",
                definition="Statuts du PatchGenerator.",
                data_used="generation.status_counts",
                records=0,
                exclusions=exclusions,
                interpretation="Aucun statut de génération persisté.",
                status="empty",
                reason="Aucun patch généré dans ce rapport.",
            )
        )
    if resolution.get("status") == "evaluated":
        rows = [
            {"indicateur": key, "valeur": _cell(value)}
            for key, value in resolution.items()
            if key not in ("per_instance", "status")
        ]
        charts.append(
            _table_chart(
                title="Résolution officielle (harness SWE-bench)",
                definition="Résultat du harness officiel ; seule source de résolution confirmée.",
                data_used="resolution",
                records=n_instances,
                exclusions=exclusions,
                interpretation="Valeurs persistées du harness officiel.",
                columns=[("indicateur", "Indicateur"), ("valeur", "Valeur persistée")],
                rows=rows,
            )
        )
    else:
        charts.append(
            _chart(
                title="Résolution officielle (harness SWE-bench)",
                definition="Résolution confirmée par le harness officiel uniquement.",
                data_used="resolution",
                records=n_instances,
                exclusions=exclusions,
                interpretation=(
                    "Aucune résolution confirmée n'est affichée : le harness n'a pas jugé ces "
                    "instances dans ce rapport."
                ),
                status="unavailable",
                reason=(
                    str(resolution.get("reason") or "Statut de résolution non évalué.")
                    + " Un patch généré n'est pas un bug résolu."
                ),
            )
        )
    validation = data.get("validation")
    if isinstance(validation, dict):
        counts = validation.get("counts") if isinstance(validation.get("counts"), dict) else {}
        if counts:
            charts.append(
                _table_chart(
                    title="États de validation persistés",
                    definition=(
                        "États distincts : génération, application, syntaxe, tests officiels, "
                        "résolution confirmée."
                    ),
                    data_used="validation.counts",
                    records=n_instances,
                    exclusions=exclusions,
                    interpretation=(
                        "Comptes persistés ; « resolved_confirmed » exige le rapport officiel."
                    ),
                    columns=[("etat", "État"), ("valeur", "Nombre persisté")],
                    rows=[{"etat": key, "valeur": _fmt(value)} for key, value in counts.items()],
                )
            )
    else:
        charts.append(
            _chart(
                title="États de validation persistés",
                definition="Taxonomie des états de validation (spec 20.4).",
                data_used="validation",
                records=n_instances,
                exclusions=exclusions,
                interpretation="États détaillés absents de ce rapport.",
                status="partial",
                reason=(
                    "Ancien schéma : états de validation non persistés ; consulter la "
                    "validation statique ou le rapport du harness."
                ),
            )
        )
    bootstrap = _bootstrap_chart(meta, n_instances, exclusions)
    if bootstrap:
        charts.append(bootstrap)
    details = [d for d in generation.get("details", []) if isinstance(d, dict)]
    summaries = []
    for index, detail in enumerate(details):
        errors = detail.get("errors") or []
        summaries.append(
            {
                "index": index,
                "instance_id": _fmt(detail.get("instance_id")),
                "status": _fmt(detail.get("status")),
                "llm_calls": _fmt(detail.get("llm_calls", generation.get("llm_calls"))),
                "patch_lines": _fmt(detail.get("patch_lines")),
                "fichiers": ", ".join(detail.get("files_considered", []) or []) or "—",
                "erreurs": "; ".join(str(e) for e in errors) if errors else "—",
            }
        )
    return {
        "report_id": report_id,
        "title": _SWEEBENCH_TITLES["resolution"],
        "charts": charts,
        "samples": summaries,
        "sample_columns": [
            ("instance_id", "instance_id"),
            ("status", "Statut génération"),
            ("llm_calls", "Appels LLM"),
            ("patch_lines", "Lignes de patch"),
            ("fichiers", "Fichiers considérés"),
            ("erreurs", "Erreurs"),
        ],
        "sample_kind": "instance",
        "raw_samples": details,
        "notes": [],
        "summary_values": [
            ("Instances", _fmt(n_instances)),
            ("Patches valides (taux persisté)", _fmt(generation.get("valid_patch_rate"))),
            ("Statut harness", _fmt(resolution.get("status"))),
            ("Résolution confirmée", "non évaluée"),
        ],
        "validation_instances": {},
    }


def _rate_rows(rates: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
    rows: list[dict[str, Any]] = []
    undefined: list[str] = []
    for key, value in rates.items():
        if value is None:
            undefined.append(key)
            continue
        rows.append({"indicateur": key, "valeur": _fmt(value)})
    return rows, undefined


def _build_swebench_static(data: dict[str, Any], report_id: str) -> dict[str, Any]:
    meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
    counts = data.get("counts") if isinstance(data.get("counts"), dict) else {}
    rates = data.get("rates") if isinstance(data.get("rates"), dict) else {}
    validation = data.get("validation") if isinstance(data.get("validation"), dict) else {}
    validation_instances = (
        validation.get("instances") if isinstance(validation.get("instances"), dict) else {}
    )
    instances_raw = [i for i in data.get("instances", []) if isinstance(i, dict)]
    n_instances = counts.get("instances_loaded", len(instances_raw))
    exclusions = "0 exclusion : les patchs vides restent comptés dans la population évaluée"
    charts: list[dict[str, Any]] = []

    if not counts or not instances_raw:
        charts.append(
            _chart(
                title="Validation statique des patchs",
                definition="Application propre et syntaxe des patchs générés.",
                data_used="counts, instances",
                records=0,
                exclusions=exclusions,
                interpretation="Aucune instance persistée dans ce rapport.",
                status="empty",
                reason="Rapport statique sans instance : aucune valeur affichée.",
            )
        )
    else:
        charts.append(
            _table_chart(
                title="Comptes de validation statique",
                definition=(
                    "Comptes persistés : patchs générés/vides, application propre, syntaxe, "
                    "portée de référence, fichiers de test touchés, chemins dangereux."
                ),
                data_used="counts",
                records=n_instances,
                exclusions=exclusions,
                interpretation=(
                    "Un patch applicable et syntaxiquement valide n'est pas une résolution ; "
                    "ces dimensions restent séparées."
                ),
                columns=[("indicateur", "Indicateur"), ("valeur", "Valeur persistée")],
                rows=[{"indicateur": key, "valeur": _fmt(value)} for key, value in counts.items()],
            )
        )
        rows, undefined = _rate_rows(rates)
        if rows:
            charts.append(
                _table_chart(
                    title="Taux de validation statique",
                    definition=(
                        "Taux persistés à dénominateur explicite ; l'application et la syntaxe "
                        "sont mesurées parmi les patchs générés."
                    ),
                    data_used="rates",
                    records=n_instances,
                    exclusions=exclusions,
                    interpretation=(
                        "Les taux portent sur des étapes distinctes et ne doivent pas être lus "
                        "comme un taux de résolution."
                    ),
                    columns=[("indicateur", "Indicateur"), ("valeur", "Valeur persistée")],
                    rows=rows,
                    status="partial" if undefined else "ok",
                    reason=(
                        "Taux non affiché(s) car dénominateur nul : " + ", ".join(undefined)
                        if undefined
                        else None
                    ),
                )
            )
        else:
            charts.append(
                _chart(
                    title="Taux de validation statique",
                    definition="Taux persistés à dénominateur explicite.",
                    data_used="rates",
                    records=n_instances,
                    exclusions=exclusions,
                    interpretation="Aucun taux affichable.",
                    status="unavailable",
                    reason=(
                        "Tous les taux sont indéfinis (dénominateur nul) : " + ", ".join(undefined)
                        if undefined
                        else "Aucun taux persisté."
                    ),
                )
            )

    harness = meta.get("harness") if isinstance(meta.get("harness"), dict) else {}
    if validation and isinstance(validation.get("counts"), dict):
        v_counts = validation["counts"]
        v_rates = validation.get("rates") if isinstance(validation.get("rates"), dict) else {}
        denominators = (
            validation.get("denominators")
            if isinstance(validation.get("denominators"), dict)
            else {}
        )
        charts.append(
            _table_chart(
                title="États de validation (génération → résolution)",
                definition=(
                    "États cumulés persistés par instance : patch_generated/patch_empty, "
                    "patch_applicable/not_applicable, syntax_valid/invalid, tests_executed/"
                    "passed/failed, resolved_confirmed / resolution_not_confirmed / "
                    "validation_unavailable."
                ),
                data_used="validation.counts, validation.instances",
                records=n_instances,
                exclusions=exclusions,
                interpretation=(
                    "Comptes et taux distincts ; seul le harness officiel produit "
                    "resolved_confirmed."
                ),
                columns=[("etat", "État"), ("valeur", "Nombre persisté")],
                rows=[{"etat": key, "valeur": _fmt(value)} for key, value in v_counts.items()],
            )
        )
        rows, undefined = _rate_rows(v_rates)
        if rows:
            denom_text = ", ".join(f"{k}={v}" for k, v in denominators.items())
            charts.append(
                _table_chart(
                    title="Taux distincts par dénominateur (états de validation)",
                    definition=(
                        "Taux persistés calculés par le script sur des dénominateurs distincts : "
                        + denom_text
                    ),
                    data_used="validation.rates, validation.denominators",
                    records=n_instances,
                    exclusions=exclusions,
                    interpretation=(
                        "Chaque taux concerne une étape précise ; « Indisponible » pour un taux "
                        "signale un dénominateur nul, jamais un zéro."
                    ),
                    columns=[("indicateur", "Indicateur"), ("valeur", "Valeur persistée")],
                    rows=rows,
                    status="partial" if undefined else "ok",
                    reason=(
                        "Taux non affiché(s) car dénominateur nul : " + ", ".join(undefined)
                        if undefined
                        else None
                    ),
                )
            )
    else:
        charts.append(
            _chart(
                title="États de validation (génération → résolution)",
                definition="Taxonomie des états de validation (spec 20.4).",
                data_used="validation",
                records=n_instances,
                exclusions=exclusions,
                interpretation="États détaillés absents du rapport.",
                status="partial",
                reason=(
                    "Rapport d'ancien schéma : validation multi-états absente ; relancer la "
                    "validation statique avec le rapport officiel."
                ),
            )
        )

    confirmed = counts.get("confirmed_resolutions")
    if harness.get("status") == "evaluated":
        charts.append(
            _table_chart(
                title="Jugement du harness officiel",
                definition="Statut persisté du harness officiel SWE-bench.",
                data_used="meta.harness",
                records=n_instances,
                exclusions=exclusions,
                interpretation=(
                    "Harness évalué ; résolutions confirmées persistées = "
                    f"{_fmt(harness.get('confirmed_resolutions', confirmed))}."
                ),
                columns=[("indicateur", "Indicateur"), ("valeur", "Valeur persistée")],
                rows=[{"indicateur": str(k), "valeur": _cell(v)} for k, v in harness.items()],
            )
        )
    else:
        charts.append(
            _chart(
                title="Jugement du harness officiel",
                definition="Résolution confirmée par le harness officiel uniquement.",
                data_used="meta.harness",
                records=n_instances,
                exclusions=exclusions,
                interpretation=(
                    "Aucune résolution confirmée n'est affichée comme résultat : le harness "
                    "officiel n'a pas fourni de jugement dans ce rapport."
                ),
                status="unavailable",
                reason=str(
                    harness.get("reason")
                    or meta.get("harness_status")
                    or "Harness officiel non évalué pour ce rapport."
                ),
            )
        )

    summaries = []
    for index, inst in enumerate(instances_raw):
        instance_id = inst.get("instance_id")
        record = validation_instances.get(instance_id)
        record = record if isinstance(record, dict) else {}
        summaries.append(
            {
                "index": index,
                "instance_id": _fmt(instance_id),
                "repo": _fmt(inst.get("repo")),
                "generation_status": _fmt(inst.get("generation_status")),
                "patch_generated": _fmt(inst.get("patch_generated")),
                "applies_cleanly": _fmt(inst.get("applies_cleanly")),
                "syntax_valid": _fmt(inst.get("syntax_valid")),
                "official_validation": _fmt(
                    record.get("official_validation", inst.get("official_validation"))
                ),
                "confirmed": _fmt(
                    record.get("confirmed_resolution", inst.get("confirmed_resolution"))
                ),
            }
        )
    return {
        "report_id": report_id,
        "title": _SWEEBENCH_TITLES["static"],
        "charts": charts,
        "samples": summaries,
        "sample_columns": [
            ("instance_id", "instance_id"),
            ("repo", "Dépôt"),
            ("generation_status", "Statut génération"),
            ("patch_generated", "Patch généré"),
            ("applies_cleanly", "Application propre"),
            ("syntax_valid", "Syntaxe valide"),
            ("official_validation", "Validation officielle"),
            ("confirmed", "Résolution confirmée"),
        ],
        "sample_kind": "instance",
        "raw_samples": instances_raw,
        "notes": [],
        "summary_values": [
            ("Instances", _fmt(n_instances)),
            ("Patchs générés", _fmt(counts.get("patches_generated"))),
            ("Applications propres", _fmt(counts.get("patches_applying_cleanly"))),
            ("Validées par harness", _fmt(counts.get("harness_validated"))),
            ("Résolutions confirmées", _fmt(counts.get("confirmed_resolutions"))),
        ],
        "validation_instances": validation_instances,
    }


# -- vues agrégées ---------------------------------------------------------------------------
def build_task_view(
    eval_root: str | Path,
    task: str,
    report_id: str | None = None,
    *,
    allowed_report_ids: set[str] | None = None,
    report_owners: dict[str, int] | None = None,
    include_presentation: bool = True,
) -> dict[str, Any]:
    """Construit la vue d'une tâche à partir des résultats persistés (ou d'un état vide/erreur)."""
    if task not in TASK_TITLES:
        raise BenchmarkAccessError("Tâche inconnue.")
    all_reports = discover_reports(eval_root, allowed_report_ids=allowed_report_ids)
    reports = [entry for entry in all_reports if entry["task"] == task]
    reports.sort(key=lambda item: (item.get("generated_at") or "", item["report_id"]), reverse=True)
    view: dict[str, Any] = {
        "task": task,
        "title": TASK_TITLES[task],
        "reports": reports,
        "selected_report": None,
        "generated_at": None,
        "records": 0,
        "status": "empty",
        "error": None,
        "charts": [],
        "samples": [],
        "sample_columns": [],
        "sample_kind": "échantillon",
        "raw_samples": [],
        "definitions": [],
        "limitations": [],
        "plain_items": [],
        "notes": [],
        "summary_values": [],
        "validation_instances": {},
    }
    if report_id is not None:
        selected = next((item for item in reports if item["report_id"] == report_id), None)
        if selected is None:
            view["status"] = "missing"
            view["error"] = "Rapport introuvable pour cette tâche."
            return view
    elif reports:
        selected = reports[0]
    else:
        return view
    view["selected_report"] = selected["report_id"]
    view["generated_at"] = selected.get("generated_at")
    view["records"] = selected.get("records") or 0
    if selected["status"] == "error":
        view["status"] = "error"
        view["error"] = selected.get("error")
        return view
    try:
        path = resolve_report_path(eval_root, task, selected["report_id"])
    except (BenchmarkAccessError, FileNotFoundError):
        view["status"] = "error"
        view["error"] = "Résultat persisté introuvable."
        return view
    data, error = _safe_json(path)
    if data is None:
        view["status"] = "error"
        view["error"] = error
        return view
    meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
    if task == "cls":
        built = _build_cls(data, selected["report_id"])
    elif task == "msg":
        built = _build_msg(data, selected["report_id"])
    elif task == "ref":
        built = _build_ref(data, selected["report_id"])
    else:
        built = _build_swebench(data, selected["report_id"])
    view.update(built)
    view["status"] = "ok"
    view["generated_at"] = meta.get("generated_at", selected.get("generated_at"))
    view["records"] = _record_count(task, data) or view["records"]
    view["definitions"] = _definitions(meta, data)
    view["limitations"] = _limitations(data, meta)
    view["plain_items"] = _plain_items(data.get("plain_language"))
    view["meta_summary"] = _meta_summary(meta, data)
    if include_presentation and isinstance(data, dict):
        view["presentation"] = build_presentation(
            task,
            selected["report_id"],
            data,
            view=view,
            report_owners=report_owners,
        )
    return view


def _meta_summary(meta: dict[str, Any], data: dict[str, Any]) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    for key, label in (
        ("benchmark", "Benchmark"),
        ("task", "Tâche"),
        ("generated_at", "Généré le"),
        ("seed", "Graine"),
        ("mode", "Mode"),
        ("flag_min_severity", "Gravité minimale d'alerte"),
        ("agents_evaluated", "Agents évalués"),
        ("active_statuses", "Statuts actifs"),
        ("match_config", "Configuration de matching"),
        ("matching_strategy", "Stratégie de matching"),
        ("thresholds_defined_before_evaluation", "Seuils définis avant évaluation"),
        ("replayed_from_results", "Rejoué depuis"),
        ("replay_note", "Note de rejeu"),
        ("dataset", "Dataset"),
        ("instances", "Instances"),
    ):
        if key in meta and meta[key] is not None:
            items.append({"label": label, "value": _plain_text(meta[key])})
    if not items:
        for key in ("task", "generated_at", "seed"):
            if key in data:
                items.append({"label": key, "value": _plain_text(data[key])})
    return items


def build_instance_view(
    eval_root: str | Path,
    task: str,
    report_id: str,
    index: int,
    *,
    allowed_report_ids: set[str] | None = None,
    report_owners: dict[str, int] | None = None,
) -> dict[str, Any] | None:
    """Détail d'un échantillon/instance à partir du rapport sélectionné."""
    view = build_task_view(
        eval_root,
        task,
        report_id,
        allowed_report_ids=allowed_report_ids,
        report_owners=report_owners,
        include_presentation=False,
    )
    if view["status"] != "ok":
        return None
    samples = view.get("raw_samples") or []
    if index < 0 or index >= len(samples):
        return None
    sample = dict(samples[index])
    if task == "swebench":
        validation_instances = view.get("validation_instances") or {}
        record = validation_instances.get(sample.get("instance_id"))
        if isinstance(record, dict):
            sample["validation_instances_record"] = record
    return {
        "task": task,
        "title": view["title"],
        "report_id": report_id,
        "index": index,
        "total": len(samples),
        "sample_kind": view["sample_kind"],
        "sample_id": sample.get("sample_id", sample.get("instance_id", f"index {index}")),
        "detail": _sample_detail(sample),
        "has_prev": index > 0,
        "has_next": index + 1 < len(samples),
    }


def _sample_detail(sample: dict[str, Any]) -> dict[str, Any]:
    fields: list[dict[str, str]] = []
    tables: list[dict[str, Any]] = []
    for key, value in sample.items():
        if isinstance(value, list) and value and all(isinstance(item, dict) for item in value):
            columns: list[str] = []
            for item in value:
                for column in item:
                    if column not in columns:
                        columns.append(column)
            rows = [{column: _cell(item.get(column)) for column in columns} for item in value]
            tables.append({"key": key, "columns": columns, "rows": rows})
        elif isinstance(value, dict):
            rows = [{"cle": str(k), "valeur": _cell(v)} for k, v in value.items()]
            tables.append({"key": key, "columns": ["cle", "valeur"], "rows": rows})
        elif isinstance(value, list):
            fields.append({"key": key, "value": _plain_text(value)})
        else:
            fields.append({"key": key, "value": _cell(value)})
    return {"fields": fields, "tables": tables}


def build_synthesis_view(
    eval_root: str | Path,
    *,
    allowed_report_ids: set[str] | None = None,
    report_owners: dict[str, int] | None = None,
    jobs: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    reports = discover_reports(eval_root, allowed_report_ids=allowed_report_ids)
    cards: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    for entry in reports:
        if entry["status"] == "error":
            errors.append(entry)
            continue
        try:
            path = resolve_report_path(eval_root, entry["task"], entry["report_id"])
        except (BenchmarkAccessError, FileNotFoundError):
            continue
        data, error = _safe_json(path)
        if data is None:
            errors.append({**entry, "status": "error", "error": error})
            continue
        meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
        presentation = build_presentation(
            entry["task"],
            entry["report_id"],
            data,
            view=None,
            report_owners=report_owners,
        )
        category = category_for(entry["task"], data)
        definition = CATEGORY_DEFS[category]
        cards.append(
            {
                "report_id": entry["report_id"],
                "task": entry["task"],
                "category_id": category,
                "category_title_key": definition["title_key"],
                "category_description_key": definition["description_key"],
                "dataset": definition["dataset"],
                "protocol_key": definition["protocol_key"],
                "title": _report_title(entry["task"], entry["report_id"], data),
                "generated_at": meta.get("generated_at") or entry.get("generated_at"),
                "records": _record_count(entry["task"], data),
                "status": "ok",
                "scope": presentation["category"]["scope"],
                "main_metrics": presentation["main_metrics"],
                "report_status": presentation["report"],
                "category": presentation["category"],
                "key_values": _synthesis_values(entry["task"], data),
                "summary": _synthesis_summary(entry["task"], data),
            }
        )
    cards.sort(key=lambda item: (item.get("generated_at") or "", item["report_id"]), reverse=True)
    stats = _evaluation_stats(cards, errors, jobs, allowed_report_ids=allowed_report_ids)
    categories = _category_summaries(cards, report_owners=report_owners)
    return {
        "cards": cards,
        "errors": errors,
        "tasks": [{"task": task, "title": title} for task, title in TASK_TITLES.items()],
        "categories": categories,
        "category_order": list(CATEGORY_ORDER),
        "category_defs": {
            key: {
                "id": value["id"],
                "task": value["task"],
                "title_key": value["title_key"],
                "description_key": value["description_key"],
                "objective_key": value["objective_key"],
                "dataset": value["dataset"],
                "protocol_key": value["protocol_key"],
            }
            for key, value in CATEGORY_DEFS.items()
        },
        "global_stats": stats,
        "status_taxonomy": list(STATUS_TAXONOMY),
        "has_data": bool(cards),
    }


def _evaluation_stats(
    cards: list[dict[str, Any]],
    errors: list[dict[str, Any]],
    jobs: list[dict[str, Any]] | None,
    *,
    allowed_report_ids: set[str] | None = None,
) -> dict[str, Any]:
    readable = {card["report_id"] for card in cards}
    job_tasks: list[tuple[str, dict[str, Any]]] = []
    for job in jobs or []:
        if not isinstance(job, dict):
            continue
        for task in job.get("dataset_tasks") or []:
            if isinstance(task, dict):
                job_tasks.append((str(job.get("id") or ""), task))
    failed_job = 0
    pending_job = 0
    skipped_job = 0
    for _, task in job_tasks:
        report_id = task.get("report_id")
        if report_id and report_id in readable:
            continue
        state = str(task.get("status") or "").lower()
        if state in {"error", "failed"}:
            failed_job += 1
        elif state in {"pending", "queued", "running", "in_progress"}:
            pending_job += 1
        elif state in {"skipped", "unavailable", "not_evaluated", "not_requested"}:
            skipped_job += 1
    generated_values = [card.get("generated_at") for card in cards if card.get("generated_at")]
    categories_evaluated = sorted(
        {card.get("category_id") for card in cards if card.get("category_id")}
    )
    return {
        "available": len(cards) + len(errors),
        "completed": len(cards),
        "not_evaluated": skipped_job,
        "failed": len(errors) + failed_job,
        "in_progress": pending_job,
        "last_evaluation_at": max(generated_values) if generated_values else None,
        "categories_evaluated": len(categories_evaluated),
        "categories_total": len(CATEGORY_ORDER),
        "category_ids_evaluated": categories_evaluated,
        "job_tasks_considered": len(job_tasks),
        "scope_filter_applied": allowed_report_ids is not None,
    }


def _category_summaries(
    cards: list[dict[str, Any]],
    *,
    report_owners: dict[str, int] | None = None,
) -> list[dict[str, Any]]:
    summaries: list[dict[str, Any]] = []
    for category in CATEGORY_ORDER:
        definition = CATEGORY_DEFS[category]
        items = [card for card in cards if card.get("category_id") == category]
        latest = items[0] if items else None
        summaries.append(
            {
                "id": category,
                "task": definition["task"],
                "title_key": definition["title_key"],
                "description_key": definition["description_key"],
                "objective_key": definition["objective_key"],
                "dataset": definition["dataset"],
                "protocol_key": definition["protocol_key"],
                "report_count": len(items),
                "report_ids": [card["report_id"] for card in items],
                "latest_report_id": latest["report_id"] if latest else None,
                "latest_generated_at": latest.get("generated_at") if latest else None,
                "latest_main_metrics": latest.get("main_metrics", []) if latest else [],
                "available": bool(items),
                "scope_counts": {
                    scope: sum(1 for card in items if card.get("scope") == scope)
                    for scope in ("official", "personal")
                },
            }
        )
    return summaries


def _synthesis_values(task: str, data: dict[str, Any]) -> list[dict[str, str]]:
    meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
    counts = meta.get("counts") if isinstance(meta.get("counts"), dict) else {}
    values: list[tuple[str, Any]] = []
    if task == "cls":
        metrics = data.get("metrics") if isinstance(data.get("metrics"), dict) else {}
        values = [
            ("Échantillons évalués", metrics.get("n_samples", data.get("n_samples"))),
            ("F1 persisté", metrics.get("f1")),
            ("Exactitude persistée", metrics.get("accuracy")),
            ("Rappel persisté", metrics.get("recall")),
            ("Précision persistée", metrics.get("precision")),
            (
                "Exclusions",
                counts.get("total_not_evaluated", 0),
            ),
        ]
    elif task == "msg":
        comment = data.get("comment_level") if isinstance(data.get("comment_level"), dict) else {}
        values = [
            ("Échantillons", comment.get("n_samples")),
            ("Rappel global persisté", comment.get("recall_all_references")),
            ("Rappel adressable persisté", comment.get("recall_addressable_references")),
            ("Précision borne basse", comment.get("precision_lower_bound")),
            ("Constats prédits", comment.get("n_predicted_findings")),
        ]
    elif task == "ref":
        metrics = data.get("metrics") if isinstance(data.get("metrics"), dict) else {}
        values = [
            ("Tentatives", metrics.get("attempted")),
            ("Raffinements valides", metrics.get("valid_refinements")),
            ("Taux valide persisté", metrics.get("valid_refinement_rate")),
            ("Taux syntaxe valide persisté", metrics.get("syntax_valid_rate")),
            ("Mode", meta.get("mode")),
        ]
    elif task == "swebench":
        kind = _swebench_kind("", data)
        if kind == "static":
            validation = data.get("validation")
            validation = validation if isinstance(validation, dict) else {}
            v_counts = validation.get("counts")
            v_counts = v_counts if isinstance(v_counts, dict) else {}
            values = [
                ("Instances", data.get("counts", {}).get("instances_loaded")),
                ("Patchs générés", data.get("counts", {}).get("patches_generated")),
                ("Applications propres", data.get("counts", {}).get("patches_applying_cleanly")),
                ("Validées harness", data.get("counts", {}).get("harness_validated")),
                (
                    "Résolutions confirmées",
                    v_counts.get(
                        "resolved_confirmed", data.get("counts", {}).get("confirmed_resolutions")
                    ),
                ),
            ]
        elif kind == "diagnosis":
            metrics = data.get("metrics") if isinstance(data.get("metrics"), dict) else {}
            values = [
                ("Instances", counts.get("instances_evaluated")),
                ("Taux reverse", metrics.get("reverse_flag_rate")),
                ("Fausses alertes forward", metrics.get("forward_false_alarm_rate")),
                ("Youden J", metrics.get("discrimination_youden_j")),
            ]
        elif kind == "resolution":
            generation = data.get("generation") if isinstance(data.get("generation"), dict) else {}
            resolution = data.get("resolution") if isinstance(data.get("resolution"), dict) else {}
            values = [
                ("Instances", generation.get("n_instances")),
                ("Patchs valides (taux)", generation.get("valid_patch_rate")),
                ("Statut harness", resolution.get("status")),
            ]
        else:
            values = [("Instances", _record_count("swebench", data))]
    return [{"label": label, "value": _fmt(value)} for label, value in values if value is not None]


def _synthesis_summary(task: str, data: dict[str, Any]) -> str:
    plain = data.get("plain_language")
    if isinstance(plain, dict) and isinstance(plain.get("result"), str):
        return plain["result"]
    meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
    if task == "ref":
        return (
            "Validité syntaxique, similarité de référence et tests fonctionnels sont "
            "présentés séparément ; aucun test fonctionnel n'est exécuté."
        )
    if task == "msg":
        return (
            "Rappel et précision au niveau commentaire ; les références non adressables "
            "ne sont pas attribuées aux agents."
        )
    if task == "cls":
        return (
            "Classe positive = commentaire de revue humain (pas bug/vulnérabilité) ; "
            "comparer aux baselines et lire les ablations."
        )
    if task == "swebench":
        kind = _swebench_kind("", data)
        if kind == "static":
            harness = meta.get("harness") if isinstance(meta.get("harness"), dict) else {}
            if harness.get("status") != "evaluated":
                return (
                    "Validation statique uniquement : aucune résolution confirmée sans "
                    "rapport du harness officiel."
                )
            return (
                "Validation statique et jugement officiel du harness sont distingués ; "
                "seul le harness confirme une résolution."
            )
        if kind == "diagnosis":
            return (
                "Détection de régression architecturale par scénarios reverse/forward ; "
                "ne mesure pas la résolution."
            )
        if kind == "resolution":
            return (
                "Génération de patchs par le PatchGenerator indépendant ; un patch généré "
                "n'est pas une résolution."
            )
    return "Rapport persisté lu sans recalcul."


def build_agents_view(
    eval_root: str | Path,
    *,
    allowed_report_ids: set[str] | None = None,
) -> dict[str, Any]:
    reports = discover_reports(eval_root, allowed_report_ids=allowed_report_ids)
    msg_rows: list[dict[str, Any]] = []
    ablation_rows: list[dict[str, Any]] = []
    notes: list[str] = []
    for entry in reports:
        if entry["task"] != "msg" or entry["status"] != "ok":
            continue
        try:
            path = resolve_report_path(eval_root, "msg", entry["report_id"])
        except (BenchmarkAccessError, FileNotFoundError):
            continue
        data, error = _safe_json(path)
        if data is None:
            continue
        by_agent = data.get("comment_level_by_agent")
        if not isinstance(by_agent, dict):
            notes.append(
                f"{entry['report_id']} : statistiques par agent absentes "
                "(rapport d'ancien schéma), non recalculées."
            )
            continue
        for agent, values in by_agent.items():
            if not isinstance(values, dict):
                continue
            msg_rows.append(
                {
                    "rapport": entry["report_id"],
                    "genere_le": entry.get("generated_at") or "—",
                    "agent": agent,
                    "constats": _fmt(values.get("n_findings")),
                    "references": _fmt(values.get("n_reference_comments")),
                    "adressables": _fmt(values.get("n_addressable_references")),
                    "rappel": _fmt(values.get("recall_all_references")),
                    "rappel_adressable": _fmt(values.get("recall_addressable_references")),
                    "precision": _fmt(values.get("precision_lower_bound")),
                    "tp": _fmt(values.get("tp")),
                    "fp": _fmt(values.get("fp")),
                    "fn": _fmt(values.get("fn")),
                    "fn_adressables": _fmt(values.get("addressable_false_negatives")),
                    "ambigus": _fmt(values.get("ambiguous_pairs")),
                    "non_evaluable": _fmt(values.get("non_evaluable_samples_for_agent")),
                }
            )
    for entry in reports:
        if entry["task"] != "cls" or entry["status"] != "ok":
            continue
        try:
            path = resolve_report_path(eval_root, "cls", entry["report_id"])
        except (BenchmarkAccessError, FileNotFoundError):
            continue
        data, error = _safe_json(path)
        if data is None:
            continue
        ablations = data.get("ablations")
        if not isinstance(ablations, dict) or not ablations.get("executed"):
            continue
        results = ablations.get("results")
        if not isinstance(results, dict):
            continue
        for removed, values in results.items():
            if not isinstance(values, dict):
                continue
            metrics = values.get("metrics") if isinstance(values.get("metrics"), dict) else {}
            conditions = (
                values.get("execution_conditions")
                if isinstance(values.get("execution_conditions"), dict)
                else {}
            )
            ablation_rows.append(
                {
                    "rapport": entry["report_id"],
                    "agent_retire": removed,
                    "agents_actifs": ", ".join(values.get("active_agents", []) or []),
                    "precision": _fmt(metrics.get("precision")),
                    "rappel": _fmt(metrics.get("recall")),
                    "f1": _fmt(metrics.get("f1")),
                    "llm_calls": _fmt(conditions.get("llm_calls")),
                    "duree_s": _fmt(values.get("elapsed_seconds")),
                }
            )
    return {
        "msg_rows": msg_rows,
        "ablation_rows": ablation_rows,
        "notes": notes,
        "has_data": bool(msg_rows or ablation_rows),
    }


def build_history_view(
    eval_root: str | Path,
    jobs: list[dict[str, Any]] | None = None,
    *,
    allowed_report_ids: set[str] | None = None,
) -> dict[str, Any]:
    reports = discover_reports(eval_root, allowed_report_ids=allowed_report_ids)
    entries = []
    for entry in reports:
        entries.append(
            {
                "report_id": entry["report_id"],
                "task": entry["task"],
                "title": entry.get("title"),
                "generated_at": entry.get("generated_at") or "—",
                "records": entry.get("records"),
                "status": entry["status"],
                "error": entry.get("error"),
            }
        )
    review_jobs = []
    for job in jobs or []:
        review_jobs.append(
            {
                "id": job.get("id"),
                "pr_url": job.get("pr_url"),
                "status": job.get("status"),
                "created_at": job.get("created_at"),
                "finished_at": job.get("finished_at") or "—",
                "llm_calls": job.get("llm_calls"),
                "error": job.get("error"),
            }
        )
    return {
        "entries": entries,
        "review_jobs": review_jobs,
        "has_data": bool(entries or review_jobs),
    }
