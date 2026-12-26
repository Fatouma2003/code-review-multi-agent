"""Validation statique sans Docker de patchs SWE-bench générés (sans harness, sans exécution).

  python scripts/run_swebench_static_eval.py --dataset workspaces/eval/swebench/subset.json \
      --predictions reports/eval/swebench_resolution/predictions.jsonl \
      --generation-results reports/eval/swebench_resolution/results.json \
      --repos-dir workspaces/eval/swebench/repos \
      --output reports/eval/swebench_static

Mesure : patchs générés, `git apply --check`, syntaxe Tree-sitter, portée des chemins,
comparaison textuelle à la référence. Ne conclut JAMAIS à une résolution SWE-bench.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import _bootstrap  # noqa: F401
from src.datasets.swe_bench.harness import check_prerequisites
from src.datasets.swe_bench.loader import load_instances
from src.datasets.swe_bench.offline_eval import evaluate_generated_patches
from src.datasets.swe_bench.workspace import RepoCache


def main() -> int:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--dataset", required=True, help="Sous-ensemble local (Parquet/JSON/JSONL)")
    p.add_argument("--predictions", required=True, help="predictions.jsonl au format officiel")
    p.add_argument(
        "--generation-results", default=None, help="results.json de run_swebench_resolution"
    )
    p.add_argument("--repos-dir", default="workspaces/swe")
    p.add_argument(
        "--repo-source", action="append", help="DEPOT=CHEMIN_OU_URL (miroir local), répétable"
    )
    p.add_argument("--output", default="reports/eval/swebench_static")
    p.add_argument("--model-name", default=None)
    p.add_argument(
        "--harness-report",
        default=None,
        help="Rapport JSON du harness officiel à combiner (états tests/résolution)",
    )
    args = p.parse_args()

    instances = load_instances(args.dataset)
    sources = {}
    for item in args.repo_source or []:
        repo, _, source = item.partition("=")
        if not source:
            raise SystemExit(f"--repo-source attend DEPOT=CHEMIN_OU_URL, reçu : {item!r}")
        sources[repo] = source
    report = evaluate_generated_patches(
        instances,
        args.predictions,
        RepoCache(args.repos_dir),
        args.generation_results,
        args.model_name,
        sources,
        args.harness_report,
    )
    prerequisites = check_prerequisites(Path(args.output))
    report["meta"]["harness_prerequisites"] = {
        "ok": prerequisites.ok,
        "problems": prerequisites.problems,
        "warnings": prerequisites.warnings,
        "info": prerequisites.info,
    }
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    counts, rates = report["counts"], report["rates"]
    print("Validation statique hors Docker (aucune résolution confirmée) :")
    for key, value in counts.items():
        print(f"  {key}: {value}")
    print("Taux :", json.dumps(rates, ensure_ascii=False))
    print("Validation par états :", json.dumps(report["validation"]["counts"], ensure_ascii=False))
    print("Taux distincts :", json.dumps(report["validation"]["rates"], ensure_ascii=False))
    print(f"Rapport : {out / 'results.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
