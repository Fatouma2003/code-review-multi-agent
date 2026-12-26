"""Évalue le DIAGNOSTIC des agents sur SWE-bench (sans patch, sans Docker, sans LLM).

  python scripts/run_swebench_diagnosis.py --dataset data/subset5.json --repos-dir workspaces/swe \
      --output reports/eval/swebench_diagnosis

Nécessite git et l'accès aux dépôts (clone partiel au premier passage). Voir
docs/EVALUATION_SWEBENCH.md : ce n'est PAS une mesure de résolution.
"""

import argparse
import json
import sys
from pathlib import Path

import _bootstrap  # noqa: F401
from src.analyzers.security.analysis import SecurityAnalyzer
from src.analyzers.security.models import SecurityRules
from src.datasets.swe_bench.diagnose import DiagnosisConfig, DiagnosisEvaluator
from src.datasets.swe_bench.loader import load_instances
from src.datasets.swe_bench.workspace import RepoCache


def parse_sources(items):
    sources = {}
    for item in items or []:
        repo, _, source = item.partition("=")
        if not source:
            raise SystemExit(f"--repo-source attend DEPOT=CHEMIN_OU_URL, reçu : {item!r}")
        sources[repo] = source
    return sources


def main() -> int:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--dataset", required=True)
    p.add_argument("--instance-ids", nargs="*", default=None)
    p.add_argument("--repos-dir", default="workspaces/swe")
    p.add_argument(
        "--repo-source", action="append", help="DEPOT=CHEMIN_OU_URL (miroir local), répétable"
    )
    p.add_argument(
        "--min-severity", default="MEDIUM", choices=["LOW", "MEDIUM", "HIGH", "CRITICAL"]
    )
    p.add_argument("--no-dependency", action="store_true")
    p.add_argument("--no-debt", action="store_true")
    p.add_argument("--security", action="store_true", help="Active l'agent Sécurité (Semgrep)")
    p.add_argument("--semgrep-config", action="append", default=None)
    p.add_argument("--dependency-max-files", type=int, default=1500)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--bootstrap", type=int, default=1000)
    p.add_argument("--output", default="reports/eval/swebench_diagnosis")
    args = p.parse_args()

    instances = load_instances(args.dataset, instance_ids=args.instance_ids)
    config = DiagnosisConfig(
        min_severity=args.min_severity,
        run_debt=not args.no_debt,
        run_dependency=not args.no_dependency,
        run_security=args.security,
        dependency_max_files=args.dependency_max_files,
    )
    security = (
        SecurityAnalyzer(rules=SecurityRules(semgrep_configs=args.semgrep_config))
        if args.semgrep_config
        else None
    )
    evaluator = DiagnosisEvaluator(
        RepoCache(args.repos_dir), config, security_analyzer=security,
        repo_sources=parse_sources(args.repo_source),
    )  # fmt: skip
    print(f"{len(instances)} instance(s) ; agents : {config}")
    report = evaluator.evaluate(instances, args.bootstrap, args.seed)

    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    m = report["metrics"]
    print(f"Alerte en « reverse » (régression) : {m['reverse_flag_rate']}")
    print(f"Fausses alarmes en « forward » (correction) : {m['forward_false_alarm_rate']}")
    print(f"Discrimination (Youden J) : {m['discrimination_youden_j']}")
    print(f"Localisation dans le correctif : {m['reverse_localization_rate']}")
    print("Instances en échec :", report["meta"]["counts"]["instances_failed"] or "aucune")
    print(f"Rapport : {out / 'results.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
