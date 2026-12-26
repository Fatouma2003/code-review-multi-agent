"""Évalue la tâche CLS (Diff Quality Estimation) de CodeReviewer sur les vrais labels y/label.

Exemple :
  python scripts/run_codereviewer_cls_eval.py --data data/cls-test.jsonl --limit 200 --seed 1 \
      --min-severity MEDIUM --output reports/eval/codereviewer_cls
"""

import argparse
import sys

import _bootstrap  # noqa: F401
from src.analyzers.security.analysis import SecurityAnalyzer
from src.analyzers.security.models import SecurityRules
from src.datasets.code_reviewer.evaluate_cls import evaluate_cls
from src.datasets.code_reviewer.loader import load_samples
from src.evaluation.report import write_report
from src.evaluation.runner import StaticAgentRunner


def parse_field_map(items):
    mapping = {}
    for item in items or []:
        key, _, value = item.partition("=")
        if not value:
            raise SystemExit(f"--field-map attend CLE=NOM_DU_CHAMP, reçu : {item!r}")
        mapping[key] = value
    return mapping or None


def main() -> int:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--data", required=True, help="Fichier cls-*.jsonl/.json ou dossier")
    p.add_argument("--limit", type=int, default=None, help="Tirage reproductible")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--agents", default="technical_debt,security",
                   help="Liste séparée par des virgules (technical_debt, security)")  # fmt: skip
    p.add_argument(
        "--semgrep-config",
        action="append",
        default=None,
        help="Règles Semgrep locales ou pack (répétable ; défaut : règles locales)",
    )
    p.add_argument("--min-severity", default="MEDIUM",
                   choices=["LOW", "MEDIUM", "HIGH", "CRITICAL"])  # fmt: skip
    p.add_argument("--bootstrap", type=int, default=1000)
    p.add_argument(
        "--ablations",
        action="store_true",
        help="Exécute réellement le workflow sans chaque agent et recalcule la décision",
    )
    p.add_argument("--field-map", action="append", help="CLE=NOM, répétable")
    p.add_argument("--output", default="reports/eval/codereviewer_cls")
    args = p.parse_args()

    agents = tuple(a.strip() for a in args.agents.split(",") if a.strip())
    security = None
    if args.semgrep_config:
        security = SecurityAnalyzer(rules=SecurityRules(semgrep_configs=args.semgrep_config))
    runner = StaticAgentRunner(security_analyzer=security, agents=agents)

    samples = load_samples(args.data, args.limit, args.seed, parse_field_map(args.field_map))
    print(f"{len(samples)} échantillon(s) chargé(s) ; agents : {', '.join(agents)}")
    report = evaluate_cls(
        samples,
        runner=runner,
        flag_min_severity=args.min_severity,
        bootstrap_resamples=args.bootstrap,
        seed=args.seed,
        run_ablations=args.ablations,
    )
    paths = write_report(report, args.output)
    print("Rapports :", *(f"\n- {k}: {v}" for k, v in paths.items()))
    counts = report["meta"]["counts"]
    print(
        "Évalués :", counts["samples_evaluated"],
        "| exclus erreurs agents :", counts["excluded_for_agent_errors"],
        "| labels manquants :", counts["missing_label"],
        "| exclusions :", counts["samples_excluded"] or "aucune",
    )  # fmt: skip
    metrics = report.get("metrics")
    if metrics:
        print(
            f"F1={metrics['f1']} MCC={metrics['mcc']} "
            f"précision={metrics['precision']} rappel={metrics['recall']} "
            f"balanced_accuracy={metrics['balanced_accuracy']}"
        )
    if report.get("ablations", {}).get("executed"):
        for removed, row in report["ablations"]["results"].items():
            row_metrics = row.get("metrics") or {}
            print(
                f"Ablation sans {removed} : F1={row_metrics.get('f1')} "
                f"MCC={row_metrics.get('mcc')} (durée {row.get('elapsed_seconds')} s)"
            )
    return 0


if __name__ == "__main__":
    sys.exit(main())
